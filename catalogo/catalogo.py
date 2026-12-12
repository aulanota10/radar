"""Catálogo de formações do alerta de concurso novo (Radar, Aula Nota 10).

Lê catalogo/formacoes.json e resolve um nome de formação, do jeito que o edital ou o
candidato escreveu, para o nome canônico do catálogo, com a grande área e a área de
avaliação da CAPES. Não interpreta requisito: isso o extrator já faz no campo
vagas[].requisito_interpretado. Aqui só se normalizam nomes.

Uso como módulo:
    from catalogo import Catalogo
    cat = Catalogo.carregar()
    cat.resolver("Licenciatura em Química")          -> registro de "Química"
    cat.resolver("Ciências", contexto="pos")         -> título genérico de pós
"""
import json, os, re, unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
ARQUIVO = os.path.join(AQUI, "formacoes.json")

# prefixos e sufixos de grau que não mudam a formação ("Licenciatura em Química" = "Química")
_PREFIXOS = (r"^(curso (superior )?de |graduacao (plena )?em |licenciatura (plena )?(em |de )?|"
             r"bacharelado (em |de )?|bacharel em |licenciado em |tecnologo em |tecnologia em |"
             r"curso superior de tecnologia em |superior de tecnologia em |habilitacao em )+")
_SUFIXOS = r" (licenciatura|bacharelado)( plena)?$"

# Chave larga (12/12/2026): segunda tentativa, só quando a chave exata não acha o nome. Além do
# que a chave já faz, ela desfaz abreviações de uso corrente, tira o nível da pós que o aluno
# costuma escrever junto ("Mestrado em Química"), iguala de/da/do/das/dos e dobra o plural de
# cada palavra ("Rede de Computadores" = "Redes de Computadores", "Agronegócio" = "Agronegócios").
# Não corrige letra trocada nem ordem de palavras: isso juntaria nomes diferentes. E só vale
# quando leva a UMA formação do catálogo; se duas formações dobram para a mesma chave larga
# ("Ciência" e "Ciências"), ela não resolve nenhuma (ver Catalogo._largas).
_ABREVIACOES = {"eng": "engenharia", "enga": "engenharia", "lic": "licenciatura", "bach": "bacharelado",
                "adm": "administracao", "ed": "educacao", "cst": "curso superior de tecnologia",
                "tecnol": "tecnologia", "grad": "graduacao"}
_PREFIXOS_LARGOS = (r"^((programa de )?pos graduacao (stricto sensu |lato sensu )?em |ppg em |"
                    r"(mestrado|doutorado)( academico| profissional)? em |especializacao em |"
                    r"residencia (medica )?em |graduado em |formacao em |"
                    r"bacharela em |licenciada em |tecnologa em |superior em )+")
_SUFIXOS_LARGOS = r" (tecnologo|tecnologia|ead|a distancia|presencial)$"
_DE = {"de", "da", "do", "das", "dos"}

NIVEIS_ACADEMICOS = ["especializacao", "mestrado", "doutorado", "livre_docencia"]


def sem_acento(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def normalizar(s):
    """minúsculas, sem acento, só letras, números e espaço simples."""
    s = sem_acento(s or "").lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def chave(s):
    """Chave de busca: normalizada e sem as palavras de grau."""
    n = normalizar(s)
    k = re.sub(_PREFIXOS, "", n)
    k = re.sub(_SUFIXOS, "", k).strip()
    return k or n


def _dobra(w):
    """Dobra uma palavra já normalizada: de/da/do viram "de" e o plural cai. Não é o singular
    correto da palavra, é só uma forma em que singular e plural coincidem."""
    if w in _DE:
        return "de"
    if len(w) > 3 and w.endswith("s"):
        w = w[:-1]
        for fim, troca in (("oe", "ao"), ("ae", "ao"), ("ai", "al"), ("ei", "el"), ("n", "m")):
            if w.endswith(fim):
                w = w[:-len(fim)] + troca
                break
    if len(w) > 4 and w.endswith(("re", "ze")):
        w = w[:-1]  # "computadores" e "computador", "raizes" e "raiz"
    return w


def chave_larga(s):
    """Chave tolerante a abreviação, nível da pós no nome, de/da/do e plural."""
    n = " ".join(_ABREVIACOES.get(w, w) for w in normalizar(s).split())
    n = re.sub(_PREFIXOS_LARGOS, "", n)
    k = chave(n)
    k = re.sub(_PREFIXOS_LARGOS, "", k)
    k = re.sub(_SUFIXOS_LARGOS, "", k).strip() or k
    k = chave(k)
    return " ".join(_dobra(w) for w in k.split())


class Catalogo:
    def __init__(self, dados):
        self.dados = dados
        self.formacoes = {f["nome"]: f for f in dados["formacoes"]}
        self.sinonimos = dados["sinonimos"]
        self.sinonimos_pos = dados.get("sinonimos_pos", {})
        self.areas = {a["nome"]: a for a in dados["areas_avaliacao"]}
        self._areas_norm = {normalizar(a): a for a in self.areas}
        self.grandes_areas = dados["grandes_areas"]
        self._ga_norm = {normalizar(g): g for g in self.grandes_areas}
        self._ga_chaves = {chave(g) for g in self.grandes_areas} | {
            "ciencias exatas e da terra", "ciencias biologicas", "engenharias", "ciencias da saude",
            "ciencias agrarias", "ciencias sociais aplicadas", "ciencias humanas",
            "linguistica letras e artes", "outra", "multidisciplinar"}
        # chave larga -> nome canônico, só onde ela leva a uma única formação
        alvos = {}
        for k, nome in list(self.sinonimos.items()) + [(n, n) for n in self.formacoes]:
            alvos.setdefault(chave_larga(k), set()).add(nome)
        self._largas = {k: next(iter(v)) for k, v in alvos.items() if len(v) == 1 and k}
        self.largas_ambiguas = {k: sorted(v) for k, v in alvos.items() if len(v) > 1}
        self._areas_largas = self._unicos((chave_larga(a), a) for a in self.areas)
        self._ga_largas = self._unicos((chave_larga(g), g) for g in self.grandes_areas)
        # nomes que esperam decisão: valem "depende da banca", nunca "não serve" (ver casamento)
        self.incertos = set(dados.get("incertos", {}))
        self.incertos_info = dados.get("incertos", {})
        # categoria de cursos escrita como curso ("Tecnólogos no eixo Informação e Comunicação"):
        # vale "depende da banca" só para quem tem curso da área indicada (decisão de 12/12/2026)
        self.categorias = dados.get("categorias", {})
        # nomes próximos, que não são a mesma formação: valem "depende da banca" entre si
        self.proximos = {}
        for a, b in dados.get("proximos", []):
            self.proximos.setdefault(a, set()).add(b)
            self.proximos.setdefault(b, set()).add(a)

    @staticmethod
    def _unicos(pares):
        alvos = {}
        for k, v in pares:
            alvos.setdefault(k, set()).add(v)
        return {k: next(iter(v)) for k, v in alvos.items() if len(v) == 1}

    @classmethod
    def carregar(cls, arquivo=ARQUIVO):
        with open(arquivo, encoding="utf-8") as f:
            return cls(json.load(f))

    # ------------------------------------------------------------ resolução
    def nome_canonico(self, nome, contexto=None):
        """Nome canônico ou None se o catálogo não conhece o nome.
        contexto: 'graduacao' ou 'pos'; alguns nomes mudam de sentido ("Ciências")."""
        if not nome:
            return None
        k = chave(nome)
        if contexto == "pos" and k in self.sinonimos_pos:
            return self.sinonimos_pos[k]
        if k in self.sinonimos:
            return self.sinonimos[k]
        if nome in self.formacoes:
            return nome
        kl = chave_larga(nome)
        if contexto == "pos" and kl in self.sinonimos_pos:
            return self.sinonimos_pos[kl]
        return self._largas.get(kl)

    def conhece(self, nome, contexto=None):
        """O catálogo sabe ler este nome? Como formação, como área de avaliação ou como grande
        área. Nome que ele não sabe ler não pode valer "não serve"."""
        return bool(self.nome_canonico(nome, contexto) or self.area_avaliacao_exata(nome or "")
                    or self._grande_area_exata(nome or ""))

    def incerto(self, nome, contexto=None):
        """Nome que o catálogo não conhece, ou que está na lista dos que esperam decisão."""
        if not nome:
            return False
        if not self.conhece(nome, contexto):
            return True
        c = self.nome_canonico(nome, contexto)
        return chave(nome) in self.incertos or (c is not None and chave(c) in self.incertos)

    def categoria(self, nome, contexto=None):
        """Registro da categoria de cursos que o nome designa, ou None."""
        c = self.nome_canonico(nome, contexto)
        return self.categorias.get(chave(nome or "")) or (self.categorias.get(chave(c)) if c else None)

    def sao_proximos(self, a, b, contexto=None):
        ca, cb = self.nome_canonico(a, contexto), self.nome_canonico(b, contexto)
        return bool(ca and cb and cb in self.proximos.get(ca, ()))

    def resolver(self, nome, contexto=None):
        c = self.nome_canonico(nome, contexto)
        return self.formacoes.get(c) if c else None

    def area_avaliacao_exata(self, nome):
        """Se o nome é uma das 50 áreas de avaliação, devolve o nome oficial."""
        return self._areas_norm.get(normalizar(nome)) or self._areas_largas.get(chave_larga(nome))

    def _grande_area_exata(self, nome):
        return self._ga_norm.get(normalizar(nome)) or self._ga_largas.get(chave_larga(nome))

    def grande_area_de(self, nome):
        """Grande área da CAPES que um nome designa, pelo nome direto ou pelo catálogo."""
        ga = self._grande_area_exata(nome)
        if ga:
            return ga
        f = self.resolver(nome)
        return f["grande_area"] if f else None

    def areas_da_formacao(self, nome, contexto=None):
        """(principal, alternativas) de área de avaliação pelo catálogo."""
        f = self.resolver(nome, contexto)
        if not f:
            a = self.area_avaliacao_exata(nome or "")
            return (a, []) if a else (None, [])
        return f.get("area_avaliacao"), list(f.get("areas_alternativas") or [])

    def e_subarea_de(self, nome, acima):
        """True se, na tabela do CNPq, `nome` fica abaixo de `acima` (Fitotecnia está em
        Agronomia). Usa a grafia dada e a canônica dos dois lados."""
        hier = self.dados.get("hierarquia_cnpq", {})
        if self._grande_area_exata(acima) or chave(acima) in self._ga_chaves:
            return False  # estar na mesma grande área não aproxima dois programas
        alvos = {chave(acima)}
        ca = self.nome_canonico(acima)
        if ca:
            alvos.add(chave(ca))
        for n in {nome, self.nome_canonico(nome) or nome}:
            if alvos & set(hier.get(chave(n), [])):
                return True
        return False

    def comeca_com(self, nome, inicio, contexto=None):
        """True se o nome do candidato começa pelo nome do edital, palavra a palavra
        ("Letras Português" começa por "Letras"), e os dois ficam na mesma área de
        avaliação, ou o nome do edital é genérico ("Engenharia"). Assim "Medicina
        Veterinária" não passa por "Medicina" nem "Educação Física" por "Educação".
        "Ciências" sozinho não vale (Ciências Sociais, Ciências Biológicas)."""
        ki = chave(inicio)
        if ki in ("ciencias", "ciencia", ""):
            return False
        c = self.nome_canonico(nome, contexto)
        ks = {chave(nome)} | ({chave(c)} if c else set())
        if not any(k != ki and k.startswith(ki + " ") for k in ks):
            return False
        fi, fn = self.resolver(inicio, contexto), self.resolver(nome, contexto)
        if not fn or not fi or not fi.get("area_avaliacao"):
            return True  # nome do candidato fora do catálogo, ou nome do edital genérico
        return fi.get("area_avaliacao") == fn.get("area_avaliacao")

    def resto_do_nome(self, nome, inicio):
        """O que sobra do nome do candidato depois do nome do edital
        ("Letras Língua Portuguesa" menos "Letras" = "lingua portuguesa")."""
        k, ki = chave(nome), chave(inicio)
        return k[len(ki):].strip() if k.startswith(ki + " ") else ""

    def areas_do_tema(self, nome, contexto=None):
        """Áreas de avaliação de um tema que pode não estar no catálogo (área do concurso,
        tema de tese): pelo catálogo; se não houver, pelo termo mais próximo acima dele
        na tabela do CNPq que o catálogo conheça."""
        partes = [nome or ""] + [x for x in re.split(r"[,:;/()]| subarea | subárea ", nome or "") if x.strip()]
        for parte in partes:
            p, alt = self.areas_da_formacao(parte.strip(), contexto)
            if p:
                return {x for x in [p] + alt if x}
        for parte in partes:
            acima = self.dados.get("hierarquia_cnpq", {}).get(chave(parte), [])
            for termo in acima:  # do mais próximo ao mais geral
                p, alt = self.areas_da_formacao(termo, contexto)
                if p:
                    return {x for x in [p] + alt if x}
        return set()

    def opcoes_graduacao(self):
        """Lista para o formulário do candidato: cursos que aparecem como graduação."""
        return sorted(n for n, f in self.formacoes.items()
                      if "graduacao" in f.get("aparece_como", []) and f["tipo"] != "grande_area")
