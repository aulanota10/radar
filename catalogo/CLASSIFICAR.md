# Classificação dos nomes novos do catálogo

Instruções para o agente que classifica os nomes de formação que o catálogo ainda não conhece. Elas repetem o método da classificação inicial de 11/10/2026, que deu as 733 formações de `formacoes.json`.

## Quando há o que classificar

O fluxo `agenda-area.yml` grava em `catalogo/pendentes.json`, de meia em meia hora e sem agente, os nomes das extrações que o catálogo não sabe ler. Variação de grafia, plural, de/da/do, abreviação e grau no nome já são resolvidas pela chave larga de `catalogo.py` e não chegam aqui. Enquanto um nome está pendente, o casamento responde "depende da banca" para a exigência que o cita, então nada some para o aluno; a classificação pode esperar a rodada seguinte do extrator. Se `nomes` está vazio, não há o que fazer.

## Entrada

O campo `nomes` de `catalogo/pendentes.json`, que é o que `atualizar_catalogo.py pendentes` gera. É uma lista de objetos com `chave` (nome normalizado), `grafias` (como os editais escrevem), `tipos` (graduacao, pos), `escalas` (curso, area_capes, grande_area_capes), `n_vagas`, `vagas` e `ex_area_vaga` (área do concurso de até duas vagas, só como contexto).

## O que produzir

Uma lista JSON com um objeto por `chave` da entrada, sem pular nenhuma, com estes campos.

- `chave`: copiada da entrada.
- `tipos`: copiado da entrada.
- `formacao`: nome canônico, com acentos e iniciais maiúsculas, sem grau ("Licenciatura em", "Bacharelado em") e sem "curso de". Antes de criar um nome novo, procure em `catalogo/formacoes.json` se a formação já existe com outra grafia, plural ou ordem de palavras; se existir, use exatamente o nome que está lá. Não junte formações diferentes: Química e Engenharia Química são distintas.
- `tipo_nome`: `curso_graduacao`, `area_pos`, `especialidade_medica`, `area_capes`, `grande_area` ou `generico`. Nome que é curso de graduação e também área (Química, Física) é `curso_graduacao`.
- `grande_area`: uma das nove de `grandes_areas` em `formacoes.json`, escrita igual. Nula só para `generico`.
- `area_avaliacao`: uma das 50 de `areas_avaliacao` em `formacoes.json`, escrita igual, a que melhor acolhe a formação. Nula só para `grande_area` e `generico`. Ela tem de pertencer à grande área escolhida, salvo nas áreas da grande área Multidisciplinar.
- `areas_alternativas`: outras áreas da mesma lista que também acolhem a formação de forma plausível (lista vazia se nenhuma).
- `confianca`: `alta`, `media` ou `baixa`.
- `obs`: uma frase curta só quando ajudar (nome truncado pelo edital, nome que junta duas áreas, nome com dois sentidos).

## Casos difíceis

Medicina I acolhe a clínica médica e as especialidades clínicas; Medicina III, as cirúrgicas, a anestesiologia, a otorrinolaringologia, a oftalmologia e a ortopedia; Medicina II, as demais (pediatria, psiquiatria, patologia, radiologia, neurologia). Residência multiprofissional e especialidades de enfermagem, farmácia, odontologia e fisioterapia vão para a área da profissão. Cursos de tecnologia vão para a área da formação correspondente. Licenciaturas interdisciplinares e programas "Ensino de X" vão para Ensino, com Educação como alternativa. Letras, Libras e línguas vão para Linguística e Literatura; Música, Teatro, Dança, Artes Visuais e Cinema, para Artes; Design, para Arquitetura, Urbanismo e Design. Na dúvida, não invente: marque `baixa` e explique em `obs`.

Três coisas não são formação e não devem entrar como formação nova. Categoria de cursos escrita como curso ("Cursos Superiores de Tecnologia na área de Computação", "Tecnólogos no eixo Informação e Comunicação") e expressão do edital que não nomeia curso ("Ensino Superior com ênfase em Inteligência Artificial") vão para a lista `incertos` de `formacoes.json`, com o edital e o motivo, e ficam para o Samuel decidir; até lá valem "depende da banca". Nome parecido com uma formação do catálogo, mas de outro curso (o tecnólogo em Produção Publicitária e o bacharelado em Publicidade e Propaganda, o tecnólogo em Energias Renováveis e a Engenharia de Energias Renováveis), entra como formação própria e o par vai para a lista `proximos`; nunca vira sinônimo. Sinônimo é só a mesma formação com outra grafia.

O passo `aplicar` confere a área contra a tabela do CNPq que está no catálogo. Se o nome está na tabela, na mesma grande área, ele grava o caminho em `area_cnpq`. Se não está, a área fica marcada como `leitura` e a confiança entra no máximo como `media`, porque área que não vem de tabela oficial só sustenta "depende da banca".

## Depois

Grave a lista num arquivo e rode `python3 catalogo/atualizar_catalogo.py aplicar --classificacao <arquivo> --relatorio <arquivo.md>`. Se houver rejeitados, corrija os campos apontados e aplique de novo só esses. O relatório vai para o relatório único da cadeia; só a seção "A conferir" pede olhar do Samuel.
