"""
publicar_na_internet.py
Cria um endereco publico e temporario (HTTPS) apontando para o servidor que
esta rodando nesta maquina, para que o prototipo possa ser aberto do celular
SEM precisar estar na mesma rede Wi-Fi.

Como funciona: o programa 'cloudflared' abre um tunel de saida ate a rede da
Cloudflare e devolve um endereco do tipo

    https://algum-nome-aleatorio.trycloudflare.com

Esse endereco chega ate o uvicorn rodando em 127.0.0.1:8000. Como e HTTPS, o
celular tambem aceita instalar o aplicativo na tela inicial (o service worker
so funciona em enderecos seguros).

USO
---
    1. em um terminal:   uvicorn app.main:app
    2. em outro:         python scripts/publicar_na_internet.py

INSTALACAO DO CLOUDFLARED (uma unica vez)
-----------------------------------------
    Windows:  winget install --id Cloudflare.cloudflared
    macOS:    brew install cloudflared
    Linux:    https://github.com/cloudflare/cloudflared/releases

AVISO DE SEGURANCA
------------------
Enquanto o tunel estiver aberto, QUALQUER PESSOA com o endereco consegue ver
e alterar os dados do prototipo: o sistema nao tem autenticacao (limitacao
ja declarada no README). Os dados sao ficticios, mas o tunel deve ser fechado
(Ctrl+C) assim que a demonstracao terminar.
"""

import shutil
import subprocess
import sys

# Endereco padrao do uvicorn nesta maquina; e para ele que o tunel aponta.
ENDERECO_LOCAL = "http://127.0.0.1:8000"

# Texto mostrado quando o cloudflared nao esta instalado, com a alternativa pela rede local.
MENSAGEM_SEM_CLOUDFLARED = """
Nao encontrei o programa 'cloudflared' nesta maquina.

Instale uma unica vez e rode este script de novo:

    Windows:  winget install --id Cloudflare.cloudflared
    macOS:    brew install cloudflared
    Linux:    baixe em https://github.com/cloudflare/cloudflared/releases

Alternativa sem instalar nada: use o celular na MESMA rede Wi-Fi do
computador, com

    uvicorn app.main:app --host 0.0.0.0 --port 8000

e acesse http://SEU_IP:8000 pelo aparelho.
"""

# Aviso exibido ao abrir o tunel, repetindo o risco declarado: sem autenticacao, qualquer
# pessoa com o endereco acessa e altera os dados.
AVISO = """
--------------------------------------------------------------------------
 TUNEL PUBLICO ABERTO
--------------------------------------------------------------------------
 O endereco https://....trycloudflare.com aparece nas linhas abaixo.
 Abra esse endereco no celular, de qualquer rede ou pelo 4G/5G.

 No celular, para instalar como aplicativo:
   Android (Chrome):  menu (tres pontos) > "Instalar aplicativo"
   iPhone (Safari):   compartilhar > "Adicionar a Tela de Inicio"

 ATENCAO: enquanto o tunel estiver aberto, qualquer pessoa com o endereco
 acessa e altera os dados. Feche com Ctrl+C ao terminar.
--------------------------------------------------------------------------
"""


def servidor_esta_no_ar():
    """Confere se o uvicorn ja esta rodando antes de abrir o tunel."""
    import urllib.error
    import urllib.request

    try:
        # GET com limite de 3 s. Um erro HTTP (ex.: 404) ainda prova que o servidor respondeu;
        # qualquer outra excecao (conexao recusada, tempo esgotado) significa servidor fora do ar.
        urllib.request.urlopen(ENDERECO_LOCAL, timeout=3)
        return True
    except urllib.error.HTTPError:
        # Respondeu alguma coisa: o servidor esta de pe.
        return True
    except Exception:
        return False


# Fluxo: confere o cloudflared, confere o servidor, mostra o aviso e abre o tunel.
def main():
    # Procura o executavel no PATH; sem ele, explica como instalar e sai com codigo 1.
    caminho_do_cloudflared = shutil.which("cloudflared")
    if not caminho_do_cloudflared:
        print(MENSAGEM_SEM_CLOUDFLARED)
        return 1

    # Nao abre o tunel se o servidor local nao esta rodando: o endereco publico nao funcionaria.
    if not servidor_esta_no_ar():
        print(f"O servidor nao respondeu em {ENDERECO_LOCAL}.")
        print("Abra outro terminal e rode antes:  uvicorn app.main:app")
        return 1

    print(AVISO)

    # O cloudflared imprime o endereco publico na propria saida; por isso ela
    # e repassada direto para o terminal, sem captura.
    try:
        return subprocess.call([
            caminho_do_cloudflared, "tunnel", "--url", ENDERECO_LOCAL,
        ])
    # Ctrl+C encerra o tunel; tratado para sair com mensagem e codigo 0, sem traceback.
    except KeyboardInterrupt:
        print("\nTunel encerrado.")
        return 0


if __name__ == "__main__":
    # O retorno de main() vira o codigo de saida do processo (0 = sucesso, 1 = erro).
    sys.exit(main())
