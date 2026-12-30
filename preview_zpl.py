import re

from PIL import Image, ImageDraw, ImageFont

CODE128 = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
]
START_B, STOP = 104, 106


def code128_modulos(texto):
    valores = [START_B] + [ord(c) - 32 for c in texto if 32 <= ord(c) <= 126]
    soma = valores[0] + sum(v * i for i, v in enumerate(valores[1:], start=1))
    valores += [soma % 103, STOP]
    barras = []
    for v in valores:
        for i, largura in enumerate(CODE128[v]):
            barras.extend([i % 2 == 0] * int(largura))
    return barras


def _fonte(tamanho, mono=False):
    nomes = ["consola.ttf", "DejaVuSansMono.ttf"] if mono else ["arialbd.ttf", "DejaVuSans-Bold.ttf"]
    for nome in nomes:
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            pass
    return ImageFont.load_default(size=tamanho)


def _num(lista, i, padrao):
    try:
        v = lista[i].strip()
        return int(float(v)) if v else padrao
    except (IndexError, ValueError):
        return padrao


def _comandos(zpl):
    zpl = zpl.strip()
    if zpl.startswith("${") and zpl.endswith("}$"):
        zpl = zpl[2:-2]
    for parte in re.split(r"(?=[\^~])", zpl):
        if len(parte) < 2:
            continue
        corpo = parte[1:]
        if corpo[0].upper() == "A" and len(corpo) > 1 and corpo[1] not in ",":
            yield "A", corpo[1:]
        else:
            yield corpo[:2].upper(), corpo[2:]


def ler_pw_ll(zpl):
    pw = ll = None
    for cmd, arg in _comandos(zpl):
        if cmd == "PW":
            pw = _num(arg.split(","), 0, None)
        elif cmd == "LL":
            ll = _num(arg.split(","), 0, None)
    return pw, ll


def renderizar(zpl, largura, altura, margem=24):
    img = Image.new("RGB", (largura + 2 * margem, altura + 2 * margem), (205, 205, 205))
    d = ImageDraw.Draw(img)
    d.rectangle([margem, margem, margem + largura - 1, margem + altura - 1], fill="white")

    avisos = []
    lh = [0, 0]
    by = {"modulo": 2, "altura": 10}
    campo = {}
    limites = []

    def desenhar_campo():
        if not campo or "dados" not in campo:
            return
        x0 = margem + lh[0] + campo.get("x", 0)
        y0 = margem + lh[1] + campo.get("y", 0)
        dados = campo["dados"]
        tipo = campo.get("tipo")

        if tipo == "BC":
            m, h = by["modulo"], campo.get("altura") or by["altura"]
            if campo.get("ft"):
                y0 -= h
            barras = code128_modulos(dados)
            for i, preta in enumerate(barras):
                if preta:
                    d.rectangle([x0 + i * m, y0, x0 + (i + 1) * m - 1, y0 + h - 1], fill="black")
            w = len(barras) * m
            fim_y = y0 + h
            if campo.get("legenda", True):
                f = _fonte(max(12, round(10.5 * m)), mono=True)
                tw = d.textlength(dados, font=f)
                d.text((x0 + (w - tw) / 2, y0 + h + 2), dados, font=f, fill="black")
                fim_y = y0 + h + 2 + f.size
            limites.append((x0, y0, x0 + w, fim_y, "código de barras"))
        elif tipo == "BARRA_NAO_SUPORTADA":
            w, h = 200, by["altura"]
            d.rectangle([x0, y0, x0 + w, y0 + h], outline="red", width=2)
            d.text((x0 + 4, y0 + 4), f"^{campo['cmd']} sem prévia", font=_fonte(14), fill="red")
            avisos.append(f"^{campo['cmd']}: tipo de código sem prévia (só o ^BC é desenhado).")
        else:
            h = campo.get("fonte_h", 18)
            f = _fonte(max(8, h))
            if campo.get("ft"):
                y0 -= h
            d.text((x0, y0), dados, font=f, fill="black")
            tw = d.textlength(dados, font=f)
            limites.append((x0, y0, x0 + tw, y0 + h, f"texto \"{dados}\""))

    for cmd, arg in _comandos(zpl):
        p = arg.split(",")
        if cmd == "LH":
            lh = [_num(p, 0, 0), _num(p, 1, 0)]
        elif cmd in ("FO", "FT"):
            campo["x"], campo["y"] = _num(p, 0, 0), _num(p, 1, 0)
            campo["ft"] = cmd == "FT"
        elif cmd == "BY":
            by["modulo"] = _num(p, 0, by["modulo"])
            by["altura"] = _num(p, 2, by["altura"])
        elif cmd == "BC":
            campo["tipo"] = "BC"
            campo["altura"] = _num(p, 1, None)
            campo["legenda"] = (p[2].strip().upper() if len(p) > 2 and p[2].strip() else "Y") != "N"
            modo = p[5].strip().upper() if len(p) > 5 else ""
            if modo and modo != "N":
                avisos.append(f"^BC modo {modo}: a prévia usa o modo normal; a largura real pode mudar.")
        elif cmd[0] == "B" and cmd not in ("BY",):
            campo["tipo"], campo["cmd"] = "BARRA_NAO_SUPORTADA", cmd
        elif cmd == "A":
            campo["fonte_h"] = _num(p, 1, 18)
        elif cmd == "FD":
            campo["dados"] = arg
        elif cmd == "SN":
            campo["dados"] = p[0]
        elif cmd == "GB":
            gw, gh, t = _num(p, 0, 1), _num(p, 1, 1), _num(p, 2, 1)
            x0 = margem + lh[0] + campo.get("x", 0)
            y0 = margem + lh[1] + campo.get("y", 0)
            d.rectangle([x0, y0, x0 + gw - 1, y0 + gh - 1], outline="black", width=max(1, t))
            limites.append((x0, y0, x0 + gw, y0 + gh, "caixa ^GB"))
            campo = {}
        elif cmd == "FS":
            desenhar_campo()
            campo = {}

    for x0, y0, x1, y1, nome in limites:
        if x1 > margem + largura:
            avisos.append(f"O {nome} passa da borda direita em {int(x1 - margem - largura)} pontos.")
        if y1 > margem + altura:
            avisos.append(f"O {nome} passa da borda de baixo em {int(y1 - margem - altura)} pontos.")
        if x0 < margem or y0 < margem:
            avisos.append(f"O {nome} começa fora da etiqueta.")

    return img, avisos
