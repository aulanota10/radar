# Catálogo de formações (base do alerta de concurso novo)

Esta pasta guarda o catálogo das formações que os editais exigem e os programas que casam o perfil de formação do candidato com as vagas do Radar. Ela serve só ao alerta de concurso novo (ferramenta 2). As outras ferramentas da plataforma partem de uma vaga que o candidato já escolheu e usam a área, os temas e o barema daquele edital, sem passar por aqui. Nada nesta pasta dispara a publicação do site.

## De onde vem o catálogo

A leitura do requisito de formação de cada vaga é feita pelo extrator, no campo `vagas[].requisito_interpretado` das extrações do aulanota10/vigia-documentos (skill extrator-concurso-docente v2.7 em diante). O catálogo não interpreta texto de edital; ele só normaliza os nomes que o extrator gravou. Em 11/10/2026, os 171 concursos e as 1.047 vagas da base traziam 5.593 menções de formação, que se reduziram a 733 formações distintas: 249 aparecem como graduação e 484 só como pós. Cada formação recebeu uma área de avaliação principal da CAPES (50 áreas em 9 grandes áreas) e as áreas alternativas que cabem. Como a CAPES classifica programas e não nomes de curso, não existe tabela oficial que leve um nome à área; a área foi atribuída por leitura, e o campo `confianca` de cada formação diz quanto ela merece crédito. O levantamento completo está nos documentos do projeto, em `claude/levantamento-formacoes-editais-11-10.md`.

## Arquivos

`formacoes.json` é o catálogo. Traz as nove grandes áreas, as 50 áreas de avaliação, as formações canônicas (tipo de nome, grande área, área principal, alternativas, confiança, se aparece como graduação ou pós) e o dicionário `sinonimos`, que leva a chave normalizada de cada grafia dos editais ao nome canônico ("QUÍMICA LICENCIATURA" e "Licenciatura em Química" viram Química). O dicionário `sinonimos_pos` vale só no contexto de pós e hoje tem um caso: "Ciências", que na graduação é a licenciatura em Ciências e na pós é o título "Doutor em Ciências", dado por programas de várias áreas. O campo `hierarquia_cnpq` traz, para cada termo da Tabela de Áreas do Conhecimento do CNPq (2025, base da tabela da CAPES), os termos acima dele, do mais próximo ao mais geral; ele liga subárea e área (Fitotecnia está em Agronomia) e localiza temas que o catálogo não conhece.

`catalogo.py` é o módulo que carrega o catálogo, normaliza nomes (`chave`) e resolve uma grafia para a formação canônica. `casamento.py` compara o perfil do candidato com todas as vagas. `atualizar_catalogo.py` cuida dos nomes novos que chegam pelas extrações, e `CLASSIFICAR.md` traz as instruções do agente que os classifica. Os testes ficam em `testes/` e rodam com `python3 -m unittest discover -s catalogo/testes`.

## O perfil do candidato

O candidato informa o que está no diploma: a graduação, com curso e grau (licenciatura, bacharelado ou tecnólogo), e cada pós, com nível, nome do programa, área de avaliação da CAPES do programa, área de concentração quando houver e se o título está concluído. A complementação pedagógica e os títulos de especialista de sociedades entram como pós de nível `certificacao`. O formulário pode sugerir a área da CAPES pelo catálogo, mas ela só conta como declarada se o candidato confirmar. O formato está no cabeçalho de `casamento.py` e há exemplos em `testes/perfis_exemplo.json`.

## O casamento

Para cada vaga, o programa percorre os caminhos do requisito interpretado e fica com o melhor. O resultado tem três níveis. A vaga **pode servir** quando a graduação e cada exigência de pós são cumpridas pelo nome (depois de passar pelo catálogo), pela área de avaliação que o candidato declarou, ou pela grande área, inclusive a deduzida pelo catálogo quando a confiança é alta. Ela **depende da banca** quando o vínculo passa por afinidade, por área de avaliação deduzida pelo catálogo, por subárea ligada pela tabela do CNPq, por área de concentração ou tese que o perfil não confirma, por título em curso, por grau não informado ou por requisito que o extrator marcou como ambíguo. Nos outros casos, ela **não serve**.

Algumas regras saíram da conferência e valem ser conhecidas. A área que o candidato declarou vale mais que a do catálogo, e as áreas alternativas do catálogo servem só para afinidade. O título superior atende o inferior na mesma área (o doutorado cobre "mestrado e doutorado em Música" e também a especialização fora da saúde), mas título acadêmico não supre residência, certificação nem título de especialista da saúde, e a residência conta como especialização. As aproximações (nome do candidato mais específico que o do edital, subárea do CNPq, área do concurso) valem só para títulos acadêmicos e nunca para especialidade médica ou odontológica. O nome mais específico só passa se os dois nomes ficarem na mesma área de avaliação, o que impede "Medicina Veterinária" de passar por "Medicina", e o que sobra do nome conta como habilitação, que tem de cobrir toda a pedida. O mesmo curso aceito em licenciatura e em bacharelado não exige grau. "Qualquer doutorado, desde que com tese no tema X" só serve a quem tem programa ligado ao tema. Exigências que não são formação, como registro em conselho, vão para os motivos como "confira também" e não mudam o nível.

Ficam fora do aviso as vagas de concurso suspenso ou cancelado, de área cancelada e as suprimidas por retificação (zero vagas sem cadastro de reserva). O resultado de cada vaga traz também o fim da inscrição, para o alerta avisar só concurso com inscrição aberta. A mensagem ao candidato nunca diz que ele se enquadra; diz que a vaga pode servir e manda conferir o requisito no edital. A proposta é avisar na hora só o "pode servir" e juntar o "depende da banca" num resumo semanal.

Para rodar à mão:

    python3 catalogo/casamento.py --vigia ../vigia-documentos --perfil perfil.json \
        --hoje AAAA-MM-DD --saida resultado.json --md resultado.md

## Nomes novos

Cada extração nova pode trazer nomes que o catálogo não conhece. O passo `pendentes` lista esses nomes; um agente os classifica seguindo `CLASSIFICAR.md`; o passo `aplicar` valida a classificação e grava no catálogo. Variante de formação existente vira só sinônimo, formação nova entra com a área dada, e o que veio com confiança baixa entra também, mas aparece no relatório como item a conferir. Em 11/10/2026 não havia nenhum nome pendente.

    python3 catalogo/atualizar_catalogo.py pendentes --vigia ../vigia-documentos --saida /tmp/pendentes.json
    python3 catalogo/atualizar_catalogo.py aplicar --classificacao /tmp/classificados.json --relatorio /tmp/catalogo.md

Esses dois passos ainda não estão na rotina agendada da cadeia. Entram nela quando o alerta de concurso novo for construído.

## Conferências

A primeira, de 11/10/2026, conferiu 89 decisões de seis perfis e está em `conferencia-2026-10-11/`. A segunda, de 11 e 12/10/2026, usou 92 perfis e seis rodadas de amostras novas, num total de 834 decisões julgadas por agentes independentes contra o texto do requisito. Nas rodadas 3 a 6, as que julgaram o programa já corrigido em amostras inéditas, 461 de 485 decisões estavam certas na hora (95%), e os 5 erros de direção (1%) saíram todos como "depende da banca", nunca como "pode servir". A rodada 6 acertou 102 de 103. O relatório, as amostras e os vereditos estão em `conferencia-2026-10-12/`, junto com os três casos que dependem de correção no extrator.

## Histórico

`medicao-2026-10-05/` guarda a tentativa anterior, `interpretar_requisitos.py`, que lia o requisito literal por regras. A medição sobre 937 vagas mostrou que as regras não tinham precisão para disparar alerta: das 50 vagas claras conferidas, só 35 estavam certas, e em perto de 7% da base o aviso iria para a pessoa errada. A leitura passou para o extrator, e o script fica ali só como registro.

## Mudanças de 11/12/2026 (conferência do requisito, seção 5/29 dos alertas)

O catálogo foi atualizado pelos passos `pendentes` e `aplicar` sobre a base de 11/12 (1.699 vagas): 336 nomes novos, dos quais 67 viraram sinônimo de formação existente e 269 entraram como formação nova, 36 com confiança baixa. O relatório está em `atualizacao-2026-12-11.md`. O catálogo estava parado desde 11/10, e nome que ele não conhece só casa por grafia idêntica, então a atualização precisa entrar na rotina da cadeia.

No `casamento.py`, quando a exigência (ou a graduação) aceita áreas afins e a formação do candidato não tem afinidade pelo catálogo mas é da mesma grande área da CAPES que a área pedida, a resposta passou de "não serve" para "depende da banca". A grande área Multidisciplinar não conta. Nos seis perfis de exemplo sobre as 1.699 vagas, 23 de 10.194 decisões mudaram, todas de "não serve" para "depende da banca". A cópia do casamento na área do aluno (`area/catalogo_radar`) ainda não tem essa mudança.


## Mudanças de 12/12/2026 (seção dos nomes de formação)

A medição do dia mostrou duas bases diferentes. No catálogo deste repositório, atualizado em 11/12, só 1 dos 1.224 nomes das extrações ativas estava sem leitura. Na cópia que a área do aluno usa, que ainda é a de 11/10, eram 341 nomes em 216 vagas de 42 concursos. A atualização de 11/12 nunca chegou ao aluno, e é a cópia que decide o aviso.

`catalogo.py` ganhou a chave larga, uma segunda tentativa que só entra quando a chave exata não acha o nome. Ela desfaz abreviações correntes (Eng., Lic., Adm., CST), tira o nível que o aluno escreve junto ("Mestrado em Química"), iguala de/da/do e dobra o plural de cada palavra, de modo que "Rede de Computadores", "Agronegócio" e "ENGENHARIA IV" chegam a Redes de Computadores, Agronegócios e Engenharias IV. Ela não corrige letra trocada nem ordem de palavras, e só vale quando leva a uma única formação: "Ciência" e "Ciências" dobram para a mesma chave e por isso nenhuma das duas é resolvida por ela. Um teste garante que nenhum sinônimo do catálogo muda de formação e que o catálogo não tem duas formações que só diferem por plural.

`formacoes.json` mudou em quatro pontos. Onze sinônimos de 11/12 juntavam cursos diferentes (Energias Renováveis com a Engenharia de Energias Renováveis, Produção Publicitária com Publicidade e Propaganda, Tecnologia Mineral com Engenharia Mineral e outros); cada nome virou formação própria e os pares foram para a lista nova `proximos`, que vale "depende da banca" entre os dois. Seis nomes que são categoria de cursos ou expressão do edital, e não nome de curso, foram para a lista nova `incertos`, que espera decisão do Samuel. Cada formação passou a dizer de onde vem a área (`fonte_area`): a tabela do CNPq, com o caminho em `area_cnpq`, quando o nome está nela na mesma grande área (196 formações), ou `leitura` (764). Três divergências com a tabela foram corrigidas pela tabela (Genética Animal, Toxicologia, Bioengenharia). E as 96 formações de 11/12 com área por leitura e confiança alta caíram para média, com o valor anterior guardado em `confianca_leitura`, porque área que não vem de tabela oficial não deve sustentar "pode servir" por área. O cadastro e-MEC e a Cine Brasil não foram consultados: continuam fora do alcance deste ambiente.

`casamento.py` ganhou duas regras, as duas no sentido de "na dúvida, mostrar" (decisão de 12/12). Nome que o catálogo não sabe ler, ou que está em `incertos`, não vale mais "não serve": se o resto do caminho é cumprido, a vaga sai como "depende da banca", com o motivo dizendo qual nome o sistema não leu. E nomes da lista `proximos` valem "depende da banca" entre si, respeitado o grau.

`atualizar_catalogo.py` ganhou o passo `rotina`, que o fluxo `agenda-area.yml` roda de meia em meia hora, sem agente: ele grava em `pendentes.json` os nomes que o catálogo não sabe ler e nunca para a agenda. O passo `aplicar` agora transforma em sinônimo a formação "nova" que só difere de uma existente por plural, marca a fonte da área e segura a confiança das áreas por leitura.

Medido com 123 perfis (os 6 de exemplo, os 92 do ensaio e 25 escritos do jeito que um aluno digita) sobre as 1.675 vagas ativas, 206.025 decisões. Da cópia da área do aluno para esta versão, 718 decisões passam de "não serve" para "depende da banca" e 187 para "pode servir"; contra o `main` de ontem, 274 e 156. Nenhuma decisão "pode servir" foi perdida. As 156 novas "pode servir" foram lidas uma a uma por motivo: 150 são o mesmo curso com outra grafia do aluno (Eng. Civil, Rede de Computadores, Ciência Biológica, Lic. em Matemática) e 6 são "ENGENHARIA IV" no edital lida como a área Engenharias IV. Das "depende da banca" novas, 119 vêm dos seis incertos, quase todas de uma vaga do IFG 02 que não exige pós.

O simulador (`simulador/casamento.js`) é um porte do `casamento.py` de outubro e não recebeu estas regras; ele precisa ser refeito antes de ser usado de novo. A cópia da área do aluno é atualizada por PR próprio no aulanota10/area-aluno.

## Categorias de cursos (12/12/2026, decisão do Samuel)

Dos seis nomes incertos, quatro passaram a ser lidos como categoria de cursos, pela lista nova `categorias` de `formacoes.json`: "Cursos Superiores de Tecnologia na área de Computação" (UFCA 63) e "Tecnólogos no eixo Informação e Comunicação" (UNIFEI 51) valem para tecnólogo de curso da área Computação; "Engenharia na Área de Computação" (UFMA 400), para curso da área Computação; "qualquer curso de Engenharia das Ciências Exatas" (UFMA 400), para bacharel em alguma Engenharia. Quem está na categoria recebe "depende da banca", nunca "pode servir", porque a área do curso vem do catálogo; quem está fora recebe "não serve". Os outros dois continuam em `incertos` por decisão: "Cursos de Tecnologia na área de Computação" na lista do doutorado da UFCA 63, e "Ensino Superior com ênfase em Inteligência Artificial" do IFG 02, que vale "depende da banca" para qualquer graduado e agora mostra um motivo próprio. Nos 123 perfis de teste nenhuma decisão mudou de nível, só o motivo de duas; a vaga do IFG segue aparecendo como "depende da banca" para 117 deles.

## Mudanças de 16/12/2026 (afinidade entre grandes áreas e nome de área como curso)

Decisões do Samuel na primeira etapa da liberação do alerta de concurso novo, todas no sentido de "na dúvida, mostrar". Nenhuma delas leva a "pode servir".

A primeira regra vale quando o edital aceita áreas afins e o mestrado ou doutorado do candidato é de outra grande área. A resposta passa de "não serve" para "depende da banca" se as duas grandes áreas estão nos treze pares vizinhos de `VIZINHAS`, se uma delas é a Multidisciplinar, ou se a graduação do candidato é da grande área pedida, que é o caso do físico com doutorado em Educação numa vaga de Física. O par Exatas e Humanas foi medido e ficou de fora, porque quase tudo o que ele trazia não fazia sentido. A regra não alcança residência, certificação nem especialidade médica, e não dispensa o nível do título.

A segunda vale quando o edital escreve o nome de uma grande área no lugar do curso ("Graduação em Engenharia", "Licenciatura em Ciências Humanas"). O bacharel ou licenciado em curso daquela área, no grau pedido, recebe "depende da banca". O tecnólogo fica fora, e quando o edital pede uma habilitação vale a habilitação.

O motivo mostrado ao aluno mudou nas exigências com `tese_na_area`. Ele só fala em tese ou dissertação quando a `nota` da extração fala; nas demais, que são alternativas aceitas sob condição, o texto é "depende da banca:" seguido da condição, e o motivo deixa de atribuir ao edital uma área que pode ser leitura nossa.

`medir_casamento.py` grava a decisão de cada perfil em cada vaga ativa e compara duas medidas; os 25 perfis escritos como um aluno digita, que em 12/12 não foram guardados, foram refeitos e estão em `testes/perfis_grafia_aluno.json`. Medido com os 123 perfis sobre as 1.709 vagas ativas de 16/12 (210.207 decisões), já com as extrações em que "título na área da Saúde" ganhou a alternativa das áreas vizinhas: 705 decisões passam de "não serve" para "depende da banca", 83 delas em vaga com inscrição aberta, e nenhuma "pode servir" foi perdida. A única "pode servir" nova é a de um médico com residência em Cirurgia Geral e doutorado em Ciências da Saúde na vaga 17 da UNCISAL, que pede título "na área da Saúde", e vem da correção da extração.

## Conferência independente de 16/12/2026 (liberação do alerta de concurso novo)

Dois conferentes Opus por vaga julgaram 640 pares de candidato e vaga, em 71 vagas sorteadas com semente fixa, lendo o requisito no edital e sem ver a resposta do sistema. A medida foi a da decisão do Samuel: nenhuma vaga compatível escondida. Em 497 respostas "não serve", sete escondiam vaga que os dois julgaram plausível ou atendida, e seis foram corrigidas aqui, com o padrão varrido na base.

No `formacoes.json`, versão 2026-12-16: seis pares novos em `proximos` (Controle e Automação, Mecatrônica, Telecomunicações, Agrimensura e Eletrônica com a engenharia de mesmo nome) e dois nomes amplos em `guarda_chuva` ("Ciências Médicas" cobre Medicina I, II e III; "Educação" cobre também a área Ensino).

No `casamento.py`: o nome amplo vale também quando o candidato não declarou a área e o catálogo sabe, com confiança alta, onde o programa fica ("Doutorado em Letras" e o programa é Linguística); quando o edital pede uma grande área, o programa tem área incerta no catálogo e a graduação do candidato é dessa grande área, a resposta é "depende da banca"; e a graduação afim de grande área vizinha vale "depende da banca" só quando o caminho exige pós e ela é cumprida sem depender de afinidade. Essa última regra saiu mais larga na primeira versão, e a confirmação com dois conferentes mostrou que 18 de 20 decisões novas dela estavam erradas (filósofo em vaga de Fisioterapia), por isso ficou estreita. As outras quatro regras foram confirmadas em 18 de 18.

A sétima vaga escondida (UFMT 2, vaga 60: tecnólogo em Análise e Desenvolvimento de Sistemas com mestrado em Ciência da Computação, numa lista fechada de graduações) levou a testar a regra "graduação fora da lista, mas da mesma área de um curso listado, com a pós cumprida". A confirmação reprovou a regra: em 15 de 20 decisões novas os dois conferentes disseram que o candidato não atende, porque a lista de graduações é fechada. A regra não entrou, e o caso continua "não serve". Da confirmação ficou só mais um par em `proximos`: Análise de Sistemas e Análise e Desenvolvimento de Sistemas.

Medido com os 123 perfis: 217 decisões passam de "não serve" para "depende da banca", 56 em vaga com inscrição aberta, e nenhuma "pode servir" ou "depende" foi perdida.
