"""
gerar_icones.py
Gera os icones do aplicativo (PNG) a partir do mesmo desenho usado no
cabecalho da interface: uma CARTEIRA com uma NOTA saindo parcialmente dela.

Os icones sao necessarios para que o navegador do celular consiga instalar o
sistema na tela inicial (Progressive Web App). O desenho e feito com codigo,
sem imagem externa e sem editor grafico, para que o resultado possa ser
reproduzido a qualquer momento.

Executar na raiz do projeto:
    python scripts/gerar_icones.py

Arquivos gerados em app/static/icones/:
    icone-192.png            icone comum
    icone-512.png            icone comum, tamanho maior
    icone-mascara-512.png    icone "maskable" do Android (margem maior)
    icone-apple-180.png      icone do iPhone/iPad
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

# Os icones sao gravados em app/static/icones/, de onde a aplicacao os serve.
PASTA_RAIZ = Path(__file__).resolve().parent.parent
PASTA_ICONES = PASTA_RAIZ / "app" / "static" / "icones"

# A carteira e desenhada EM VERDE, sobre um fundo claro esverdeado. O verde
# vai de um tom mais vivo a um mais escuro, o mesmo gradiente do estilo.css.
VERDE_CLARO = (16, 185, 129)
VERDE_ESCURO = (4, 120, 87)
FUNDO_CLARO = (255, 255, 255)
FUNDO_ESVERDEADO = (212, 240, 228)

# Valor usado ao desenhar na mascara: 255 e "aqui entra a tinta verde".
TINTA = 255

# O desenho e descrito num sistema de coordenadas de 24 x 24 unidades,
# igual ao do SVG usado no HTML. Assim o icone e a interface nao divergem.
LADO_DO_DESENHO = 24.0

# Corpo da carteira: retangulo arredondado.
CARTEIRA = (2.8, 7.2, 21.2, 19.8)
RAIO_DA_CARTEIRA = 3.0

# Nota saindo por cima da carteira. A base da nota coincide exatamente com a
# borda superior da carteira, e por isso ela parece guardada pela metade.
NOTA = [(7.8, 7.2), (9.2, 2.6), (17.4, 4.9), (16.0, 7.2)]
CENTRO_DA_NOTA = (13.0, 5.5)
RAIO_DO_CENTRO_DA_NOTA = 0.8

# Fecho da carteira: um ponto na lateral direita, dentro do corpo.
FECHO = (17.6, 13.5)
RAIO_DO_FECHO = 1.0

# Espessura do traco em unidades do desenho de 24 (convertida em pixels pela escala).
ESPESSURA_DO_TRACO = 1.55

# Multiplicador usado para desenhar grande e reduzir depois: e o que deixa as
# bordas suaves sem precisar de biblioteca de antisserrilhado.
AMPLIACAO = 4


def montar_gradiente(lado, cor_inicial, cor_final):
    """Cria um quadrado com gradiente na diagonal, do canto superior esquerdo."""
    # O gradiente e calculado num quadrado pequeno e depois ampliado: evita
    # percorrer milhoes de pixels em Python.
    pequeno = Image.new("RGB", (64, 64))
    pixels = pequeno.load()
    for y in range(64):
        for x in range(64):
            # proporcao vai de 0 (canto superior esquerdo) a 1 (inferior direito): 126 = 63 + 63, a
            # maior soma x + y no quadrado de 64; cada canal de cor e interpolado linearmente.
            proporcao = (x + y) / 126.0
            pixels[x, y] = tuple(
                round(inicio + (fim - inicio) * proporcao)
                for inicio, fim in zip(cor_inicial, cor_final)
            )
    # Amplia com o filtro LANCZOS (suave) e converte para RGBA, para aceitar transparencia.
    return pequeno.resize((lado, lado), Image.LANCZOS).convert("RGBA")


def arredondar_cantos(imagem, raio):
    """Aplica cantos arredondados à imagem, no estilo dos ícones de aplicativo."""
    # Mascara em tons de cinza: 255 (opaco) dentro do retangulo arredondado e 0 (transparente)
    # fora; ela vira o canal alfa da imagem.
    mascara = Image.new("L", imagem.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle(
        (0, 0, imagem.size[0] - 1, imagem.size[1] - 1), radius=raio, fill=255
    )
    imagem.putalpha(mascara)
    return imagem


def desenhar_logotipo(desenho, deslocamento, escala):
    """
    Desenha a carteira com a nota, convertendo as coordenadas de 24 unidades
    para pixels. 'deslocamento' é a margem à esquerda e acima.
    """
    # Converte coordenadas do desenho (0 a 24) em pixels: multiplica pela escala e soma a margem.
    def ponto(x, y):
        return (deslocamento + x * escala, deslocamento + y * escala)

    # Converte um retangulo (x0, y0, x1, y1) do desenho nos seus dois cantos em pixels.
    def caixa(coordenadas):
        x0, y0, x1, y1 = coordenadas
        return [ponto(x0, y0), ponto(x1, y1)]

    # Espessura do traco em pixels, com no minimo 2 pixels.
    traco = max(2, round(ESPESSURA_DO_TRACO * escala))

    # 1) A nota vem primeiro, atrás da carteira.
    # Contorno fechado repetindo o primeiro ponto no fim; joint="curve" arredonda as juncoes.
    contorno_da_nota = [ponto(x, y) for x, y in NOTA]
    desenho.line(
        contorno_da_nota + [contorno_da_nota[0]],
        fill=TINTA, width=traco, joint="curve",
    )
    centro_x, centro_y = ponto(*CENTRO_DA_NOTA)
    raio_centro = RAIO_DO_CENTRO_DA_NOTA * escala
    desenho.ellipse(
        (centro_x - raio_centro, centro_y - raio_centro,
         centro_x + raio_centro, centro_y + raio_centro),
        outline=TINTA, width=traco,
    )

    # 2) O corpo da carteira, por cima da base da nota.
    desenho.rounded_rectangle(
        caixa(CARTEIRA), radius=RAIO_DA_CARTEIRA * escala,
        outline=TINTA, width=traco,
    )

    # 3) O fecho da carteira.
    fecho_x, fecho_y = ponto(*FECHO)
    raio_fecho = RAIO_DO_FECHO * escala
    desenho.ellipse(
        (fecho_x - raio_fecho, fecho_y - raio_fecho,
         fecho_x + raio_fecho, fecho_y + raio_fecho),
        fill=TINTA,
    )


def gerar_icone(lado, margem_relativa, cantos_arredondados):
    """
    Monta um ícone completo.

    margem_relativa    espaço livre em volta do desenho (0,18 = 18% de cada lado)
    cantos_arredondados  False produz um quadrado cheio, exigido pelo formato
                         "maskable" do Android, que recorta o ícone sozinho.
    """
    # Trabalha em tamanho ampliado; a escala encaixa as 24 unidades do desenho no espaco que
    # sobra depois de tirar a margem dos dois lados.
    lado_ampliado = lado * AMPLIACAO
    margem = lado_ampliado * margem_relativa
    escala = (lado_ampliado - 2 * margem) / LADO_DO_DESENHO

    # Fundo claro do ícone.
    imagem = montar_gradiente(lado_ampliado, FUNDO_CLARO, FUNDO_ESVERDEADO)

    # A carteira é desenhada primeiro numa máscara em preto e branco, e só
    # depois o verde é aplicado através dela. É o que permite que o traço
    # tenha gradiente, e não uma cor chapada.
    mascara = Image.new("L", (lado_ampliado, lado_ampliado), 0)
    desenhar_logotipo(ImageDraw.Draw(mascara), margem, escala)

    verde = montar_gradiente(lado_ampliado, VERDE_CLARO, VERDE_ESCURO)
    # Cola o gradiente verde apenas onde a mascara recebeu tinta.
    imagem.paste(verde, (0, 0), mascara)

    # Raio de 22% do lado para os cantos arredondados.
    if cantos_arredondados:
        imagem = arredondar_cantos(imagem, round(lado_ampliado * 0.22))

    # Reduz ao tamanho final; a reducao com LANCZOS e o que suaviza as bordas.
    return imagem.resize((lado, lado), Image.LANCZOS)


def main():
    # Cria a pasta dos icones se ainda nao existir.
    PASTA_ICONES.mkdir(parents=True, exist_ok=True)

    # Cada item: (nome do arquivo, lado em pixels, margem relativa, cantos arredondados).
    arquivos = [
        ("icone-192.png", 192, 0.17, True),
        ("icone-512.png", 512, 0.17, True),
        # O Android recorta o icone "maskable"; por isso a margem e maior e o
        # fundo ocupa o quadrado inteiro.
        ("icone-mascara-512.png", 512, 0.27, False),
        # O iPhone (apple-touch-icon) recebe o quadrado cheio, sem cantos
        # transparentes: o proprio iOS arredonda os cantos do icone.
        ("icone-apple-180.png", 180, 0.17, False),
    ]

    # Gera e salva cada PNG, mostrando o caminho relativo a raiz do projeto.
    for nome, lado, margem, arredondar in arquivos:
        caminho = PASTA_ICONES / nome
        gerar_icone(lado, margem, arredondar).save(caminho, "PNG")
        print(f"gerado: {caminho.relative_to(PASTA_RAIZ)}  ({lado}x{lado})")

    print("\nConcluido. Os icones sao lidos pelo manifest.webmanifest.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
