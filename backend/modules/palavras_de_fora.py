"""V9.6.3 (mobile, revisão do PR 255): o vocabulário das frases de memória que podem sair deste PC.

Antes a regra procurava sinais de nome próprio (maiúscula depois de "com o", palavra de família), e "Bruno adora flores",
"janta com o bruno" ou "treina na smartfit" passavam: nome escrito em minúscula não tem sinal nenhum. Aqui é o contrário:
a frase só sai se TODAS as palavras dela forem conhecidas. Palavra que não está aqui pode ser gente, lugar ou empresa, e fica.

Ao acrescentar: nada que também seja nome, sobrenome, bairro ou loja (rosa, lima, clara, vitória, oliveira, natal).
"""
from __future__ import annotations

import re

_LIGACAO = """a o as os e ou um uma uns umas de do da dos das no na nos nas em ao aos pelo pela por para pra pro com sem que mais menos
muito muita muitos muitas bem mal so tambem mas nao nunca sempre quase as vezes quando antes depois durante entre ate todo toda todos
todas cada meu minha meus minhas eu ele isso este esse esta essa estas estes seu sua favorito favorita favoritos favoritas principal
hobby hobbies time tipo jeito vez vezes tudo nada algo outro outra ainda ja e sao ser estar fazer faz faco"""

_VERBOS = """gosto gosta gostar adoro adora amo ama prefiro prefere preferir curto curte odeio odeia detesto detesta torco torce torcer costumo costuma
treino treina treinar acordo acorda acordar durmo dorme dormir almoco almoca almocar janto janta jantar corro corre correr caminho caminha
caminhar pedalo pedala pedalar nado nada nadar leio le ler assisto assiste assistir ouco ouve ouvir escuto escuta escutar jogo joga jogar bebo bebe beber
como come comer tomo toma tomar cozinho cozinha cozinhar descanso descansa descansar medito medita meditar danco danca dancar toco toca tocar"""

_TEMPO = """manha manhas tarde tardes noite noites madrugada cedo hora horas minuto minutos dia dias semana semanas fim mes meses ano anos meio
segunda segundas terca tercas quarta quartas quinta quintas sexta sextas feira feiras sabado sabados domingo domingos diariamente util uteis
h min km quilometro quilometros verao inverno outono primavera frio calor chuva sol"""

_COMIDA = """comida comidas cafe cha agua suco sucos leite acucar adocante sal pimenta doce doces salgado salgados amargo quente gelado gelada fria
forte fraco pao paes queijo queijos presunto manteiga ovo ovos arroz feijao macarrao massa massas lasanha pizza pizzas hamburguer sanduiche
batata batatas frita fritas salada saladas legumes verduras fruta frutas banana maca laranja abacaxi manga morango morangos melancia uva uvas abacate acai carne
carnes frango peixe peixes camarao churrasco sushi temaki japonesa italiana mexicana brasileira arabe chocolate chocolates sorvete sorvetes bolo
bolos pudim brigadeiro pipoca tapioca cuscuz sopa sopas iogurte granola aveia cereal castanha amendoim cebola alho tomate cenoura
cerveja cervejas vinho vinhos tinto refrigerante refrigerantes vegetariana vegetariano vegana vegano integral cha verde preto mate erva"""

_LAZER = """musica musicas banda bandas rock pop samba pagode sertanejo funk rap trap jazz blues reggae metal forro bossa classica classico
eletronica lofi instrumental mpb filme filmes serie series desenho desenhos anime animes manga mangas documentario documentarios
novela novelas podcast podcasts livro livros leitura ficcao cientifica fantasia terror suspense comedia comedias romance romances drama
acao aventura misterio historia super herois heroi jogo jogos game games videogame videogames rpg estrategia corrida corridas luta
tiro plataforma futebol basquete volei tenis natacao ciclismo bicicleta musculacao yoga pilates alongamento
xadrez quebra cabeca fotografia pintura violao guitarra bateria piano teclado canto danca viagem viagens cachorros gatos animais
plantas flores cor cores azul amarelo vermelho verde preto roxo laranja cinza claro escuro praia praias montanha
silencio dos anos antigo antiga antigos antigas novo nova novos novas nacional nacionais internacional internacionais"""

_JARVIS = """jarvis resposta respostas responda responder fale falar fala falas voz volume baixo alto baixa alta curta curtas curto curtos
longa longas longo longos breve breves direta diretas direto detalhe detalhes detalhada detalhadas simples formal formais informal
piada piadas humor aviso avisos avise avisar notificacao notificacoes briefing tema escuro claro chame chamado chamar senhor
devagar rapido rapida rapidas portugues lembretes resumo resumos objetivo objetiva objetivas"""

PALAVRAS = frozenset(" ".join((_LIGACAO, _VERBOS, _TEMPO, _COMIDA, _LAZER, _JARVIS)).split())

# valem só em frase de torcida: sozinhos, "santos" é gente e "são paulo" é lugar
TIMES = frozenset("""palmeiras corinthians santos sao paulo flamengo fluminense vasco gama botafogo gremio internacional inter cruzeiro atletico
mineiro paranaense goianiense bahia vitoria sport recife fortaleza ceara bragantino juventude cuiaba goias coritiba chapecoense america
mirassol novorizontino guarani ponte preta portuguesa nautico santa cruz selecao brasileira brasil verdao timao mengao tricolor peixe real madrid
barcelona""".split())
_TORCIDA = re.compile(r"^(?:(?:eu|ele)\s+)?(?:torco|torce|torcer)\s+(?:para|pra|pro|pelo|pela)\s+(?:(?:o|a)\s+)?(?P<time>.+)$")
_NUMERO = re.compile(r"\d{1,2}(?:h(?:\d{2})?|km|min)?")
# quem manda na frase é o senhor: ela começa pelo verbo (ou por "não", "meu time..."), nunca por alguém
_COMECO = re.compile(r"^(?:(?:eu|ele|nao|nunca|sempre|as\s+vezes)\s+)*(?:"
                     + "|".join(sorted(_VERBOS.split(), key=len, reverse=True)) + r"|(?:o\s+|a\s+)?(?:meu|minha)|responda|fale|avise|(?:me\s+)?chame|voz|respostas?)\b")


def conhecida(norm: str) -> bool:
    """A frase normalizada só tem palavras daqui? Nome próprio escondido em qualquer posição reprova."""
    frase = " ".join(re.findall(r"[a-z0-9]+", norm))
    if not _COMECO.match(frase):
        return False
    m = _TORCIDA.match(frase)
    if m:
        return all(p in TIMES for p in m.group("time").split())
    return all(p in PALAVRAS or _NUMERO.fullmatch(p) for p in frase.split())
