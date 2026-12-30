import json
import os
import re
import socket
import sys
import threading
from datetime import datetime

import pandas as pd
import requests
from openpyxl import load_workbook

try:
    import win32print
except ImportError:
    win32print = None

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG =os.path.join(BASE_DIR, "impressoras.json")
CONFIG_APP = os.path.join(BASE_DIR, "config.json")
ARQUIVO_PADRAO = os.path.join(BASE_DIR, "VBA IMPRIMIR INV.xlsm")


def _ler_config_app():
    if os.path.exists(CONFIG_APP):
        with open(CONFIG_APP, encoding="utf-8") as f:
            return json.load(f)
    return {}


def definir_planilha(caminho):
    global ARQUIVO
    caminho = os.path.expandvars(caminho.strip().strip('"'))
    if not os.path.isfile(caminho):
        raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")
    cfg = _ler_config_app()
    cfg["planilha"] = caminho
    with open(CONFIG_APP, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    ARQUIVO = caminho


NOME_PLANILHA = "VBA IMPRIMIR INV.xlsm"


def _pastas_onedrive():
    pastas = []
    for var in ("OneDriveCommercial", "OneDrive", "OneDriveConsumer"):
        if os.environ.get(var):
            pastas.append(os.environ[var])
    try:
        import winreg

        base = r"Software\SyncEngines\Providers\OneDrive"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sub:
                        pastas.insert(0, winreg.QueryValueEx(sub, "MountPoint")[0])
                except OSError:
                    pass
    except OSError:
        pass
    vistos, resultado = set(), []
    for p in pastas:
        chave = os.path.normcase(os.path.normpath(p))
        if chave not in vistos and os.path.isdir(p):
            vistos.add(chave)
            resultado.append(p)
    return resultado


PASTA_EQUIPE = "CONTROLE DE IMPRESSÃO DE INV"
ATALHO_EQUIPE = "Inventário Adidas - General"


def _norm(txt):
    import unicodedata
    return unicodedata.normalize("NFC", txt).casefold()


def _xlsm_na_pasta(pasta, nome):
    try:
        arquivos = [a for a in os.listdir(pasta) if not a.startswith("~$")]
    except OSError:
        return None
    for a in arquivos:
        if _norm(a) == _norm(nome):
            return os.path.join(pasta, a)
    xlsm = sorted(a for a in arquivos if a.lower().endswith(".xlsm"))
    return os.path.join(pasta, xlsm[0]) if xlsm else None


def procurar_planilha_onedrive(nome=NOME_PLANILHA, profundidade=6):
    raizes = _pastas_onedrive()

    for raiz in raizes:
        candidatos = [
            os.path.join(raiz, ATALHO_EQUIPE, PASTA_EQUIPE),
            os.path.join(raiz, PASTA_EQUIPE),
            os.path.join(raiz, "General", PASTA_EQUIPE),
        ]
        for pasta in candidatos:
            if os.path.isdir(pasta):
                achado = _xlsm_na_pasta(pasta, nome)
                if achado:
                    return achado

    alvo, alvo_pasta = _norm(nome), _norm(PASTA_EQUIPE)
    for raiz in raizes:
        nivel_raiz = raiz.rstrip("\\/").count(os.sep)
        for atual, dirs, arquivos in os.walk(raiz):
            if atual.count(os.sep) - nivel_raiz >= profundidade:
                dirs[:] = []
            dirs[:] = [d for d in dirs if not d.startswith((".", "~"))]
            for a in arquivos:
                if _norm(a) == alvo:
                    return os.path.join(atual, a)
            if _norm(os.path.basename(atual)) == alvo_pasta:
                achado = _xlsm_na_pasta(atual, nome)
                if achado:
                    return achado
    return None


def _resolver_planilha():
    if os.environ.get("INV_PLANILHA"):
        return os.environ["INV_PLANILHA"]
    salvo = _ler_config_app().get("planilha")
    if salvo and os.path.isfile(salvo):
        return salvo
    achado = procurar_planilha_onedrive()
    if achado:
        try:
            definir_planilha(achado)
        except OSError:
            pass
        return achado
    return ARQUIVO_PADRAO


ARQUIVO = _resolver_planilha()

_LOCK = threading.Lock()


def carregar_impressoras_rede():
    if not os.path.exists(CONFIG):
        return []
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def salvar_impressoras_rede(lista):
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(lista, f, indent=2, ensure_ascii=False)


def listar_impressoras_windows():
    if win32print is None:
        return []
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return [p[2] for p in win32print.EnumPrinters(flags)]


ZPL_PADRAO = "${^XA^FO04,15^BY2,2,35^BC,,Y^SN{LPN},1,Y^FS^PQ{QTDE},0,1,Y^XZ}$"


def carregar_modelo_zpl():
    return _ler_config_app().get("zpl") or ZPL_PADRAO


def salvar_modelo_zpl(modelo):
    cfg = _ler_config_app()
    if modelo.strip() == ZPL_PADRAO:
        cfg.pop("zpl", None)
    else:
        cfg["zpl"] = modelo.strip()
    with open(CONFIG_APP, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def validar_modelo_zpl(modelo):
    erros = []
    if "{LPN}" not in modelo:
        erros.append("Falta {LPN} (número inicial do lote).")
    if "{QTDE}" not in modelo:
        erros.append("Falta {QTDE} (quantidade).")
    if "^XA" not in modelo.upper() or "^XZ" not in modelo.upper():
        erros.append("O ZPL precisa ter ^XA (início) e ^XZ (fim).")
    return erros


def gerar_zpl(lpn_inicial, quantidade, modelo=None):
    modelo = (modelo or carregar_modelo_zpl()).strip()
    return modelo.replace("{LPN}", str(lpn_inicial)).replace("{QTDE}", str(quantidade))


def formatar_lpn(numero, modelo=None):
    digitos = len(str(modelo).strip()) - 3 if modelo else 10
    return "INV" + str(numero).zfill(digitos)


def numero_do_lpn(lpn):
    return int(str(lpn).strip().upper().replace("INV", ""))


def imprimir_http(zpl, ip, timeout=10):
    url = ip if ip.startswith("http") else f"http://{ip}/pstprnt"
    resp = requests.post(
        url,
        data=zpl.encode("utf-8"),
        headers={"Content-Type": "text/plain"},
        timeout=timeout,
    )
    resp.raise_for_status()


def _host_porta(destino, porta_padrao):
    destino = destino.replace("http://", "").replace("https://", "").split("/")[0]
    if ":" in destino:
        host, porta = destino.rsplit(":", 1)
        return host, int(porta)
    return destino, porta_padrao


def imprimir_raw_tcp(zpl, destino, timeout=10):
    with socket.create_connection(_host_porta(destino, 9100), timeout=timeout) as s:
        s.sendall(zpl.encode("utf-8"))


def imprimir_windows(zpl, impressora):
    if win32print is None:
        raise RuntimeError("pywin32 não instalado (pip install pywin32).")
    h = win32print.OpenPrinter(impressora)
    try:
        win32print.StartDocPrinter(h, 1, ("IMPRESSAO INV", None, "RAW"))
        win32print.StartPagePrinter(h)
        win32print.WritePrinter(h, zpl.encode("utf-8"))
        win32print.EndPagePrinter(h)
        win32print.EndDocPrinter(h)
    finally:
        win32print.ClosePrinter(h)


def enviar(zpl, modo, destino):
    if modo == "HTTP":
        imprimir_http(zpl, destino)
    elif modo == "TCP 9100":
        imprimir_raw_tcp(zpl, destino)
    elif modo == "Windows":
        imprimir_windows(zpl, destino)
    else:
        raise ValueError(f"Modo desconhecido: {modo}")


def _consultar(s, comando, timeout):
    s.sendall(comando)
    s.settimeout(timeout)
    dados = b""
    try:
        while True:
            parte = s.recv(4096)
            if not parte:
                break
            dados += parte
            if comando == b"~HI" and b"\x03" in dados:
                break
            pos = dados.upper().find(b"LABEL LENGTH")
            if pos >= 0 and b"\n" in dados[pos:]:
                break
    except OSError:
        pass
    return dados.decode("ascii", "ignore")


def ler_config_impressora(destino, timeout=3):
    host, porta = _host_porta(destino, 9100)
    with socket.create_connection((host, porta), timeout=timeout) as s:
        hi = _consultar(s, b"~HI", 2).strip("\x02\x03\r\n ")
        hh = _consultar(s, b"^XA^HH^XZ", 3)

    dpi = None
    m = re.search(r"(\d+)\s*/\s*MM", hh, re.I)
    if m:
        dpi = {6: 152, 8: 203, 12: 300, 24: 600}.get(int(m.group(1)))
    if not dpi:
        m = re.search(r"(\d{3})\s*dpi", hi, re.I)
        if m:
            dpi = {200: 203, 203: 203, 300: 300, 600: 600}.get(int(m.group(1)))

    def valor(rotulo):
        for linha in hh.splitlines():
            if rotulo in linha.upper():
                m = re.search(r"\d+", linha)
                if m:
                    return int(m.group())
        return None

    return {
        "modelo": hi.split(",")[0] if hi else "",
        "dpi": dpi,
        "largura_pontos": valor("PRINT WIDTH"),
        "comprimento_pontos": valor("LABEL LENGTH"),
        "resposta": hh.strip("\x02\x03\r\n "),
    }


def carregar_etiqueta():
    return _ler_config_app().get("etiqueta", {})


def salvar_etiqueta(dados):
    cfg = _ler_config_app()
    cfg["etiqueta"] = dados
    with open(CONFIG_APP, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def testar_conexao(destino, modo="HTTP", timeout=3):
    if modo == "TCP 9100":
        host, porta = _host_porta(destino, 9100)
        try:
            with socket.create_connection((host, porta), timeout=timeout):
                return True, f"Porta {porta} aberta em {host}"
        except OSError as e:
            return False, f"{host}:{porta}: {e}"
    host, porta = _host_porta(destino, 80)
    try:
        r = requests.get(f"http://{host}:{porta}/", timeout=timeout)
        return True, f"{host}:{porta} respondeu (HTTP {r.status_code})"
    except requests.RequestException as e:
        return False, f"{host}:{porta}: sem resposta ({type(e).__name__})"


def ler_controle():
    wb = load_workbook(ARQUIVO, read_only=True, data_only=True)
    ws = wb["CONTROLE"]
    dados = {
        "ultimo_lpn": ws["B4"].value,
        "data_ultima": ws["B6"].value,
        "usuario_ultimo": ws["B8"].value,
        "qtd_ultima": ws["B10"].value,
        "proximo_lote": str(ws["B12"].value).strip(),
    }
    wb.close()
    return dados


def ler_aba(nome):
    return pd.read_excel(ARQUIVO, sheet_name=nome, engine="openpyxl")


def listar_abas():
    wb = load_workbook(ARQUIVO, read_only=True)
    nomes = wb.sheetnames
    wb.close()
    return nomes


def _verificar_gravavel():
    try:
        with open(ARQUIVO, "r+b"):
            pass
    except PermissionError:
        raise PermissionError(
            "A planilha está aberta/bloqueada (feche no Excel antes de imprimir)."
        )


def imprimir_lote(quantidade, modo, destino, usuario, modelo=None):
    if quantidade < 1:
        raise ValueError("Quantidade deve ser >= 1.")
    modelo = modelo or carregar_modelo_zpl()
    erros = validar_modelo_zpl(modelo)
    if erros:
        raise ValueError(" ".join(erros))

    with _LOCK:
        _verificar_gravavel()

        wb = load_workbook(ARQUIVO, keep_vba=True)
        ws_controle = wb["CONTROLE"]
        ws_historico = wb["HISTORICO"]

        lpn_inicial = str(ws_controle["B12"].value).strip()
        numero_atual = numero_do_lpn(lpn_inicial)
        lpn_final = formatar_lpn(numero_atual + quantidade - 1, lpn_inicial)
        novo_lote = formatar_lpn(numero_atual + quantidade, lpn_inicial)

        enviar(gerar_zpl(lpn_inicial, quantidade, modelo), modo, destino)

        agora = datetime.now()
        linha = ws_historico.max_row + 1
        for col, valor in enumerate(
            [agora, usuario, lpn_inicial, lpn_final, quantidade, f"{modo}: {destino}"],
            start=1,
        ):
            ws_historico.cell(linha, col).value = valor

        ws_controle["B4"] = lpn_final
        ws_controle["B6"] = agora
        ws_controle["B8"] = usuario
        ws_controle["B10"] = quantidade
        ws_controle["B12"] = novo_lote

        wb.save(ARQUIVO)
        wb.close()

    return {
        "inicial": lpn_inicial,
        "final": lpn_final,
        "quantidade": quantidade,
        "proximo": novo_lote,
    }
