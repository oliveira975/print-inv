import getpass
import os

import streamlit as st

import preview_zpl as pz
import zebra_core as zc

st.set_page_config(page_title="Impressão INV", layout="wide")
st.title("Controle de Impressão INV")

planilha_ok = os.path.isfile(zc.ARQUIVO)

with st.expander(f"Planilha: `{zc.ARQUIVO}`", expanded=not planilha_ok):
    st.caption("No Explorador, clique com o botão direito na planilha, Copiar como caminho, e cole abaixo.")
    novo = st.text_input(
        "Caminho completo da planilha",
        placeholder=r"C:\Users\voce\OneDrive - Empresa\Equipe\VBA IMPRIMIR INV.xlsm",
    )
    b1, b2 = st.columns(2)
    if b1.button("Usar esta planilha", disabled=not novo):
        try:
            zc.definir_planilha(novo)
            st.rerun()
        except FileNotFoundError as e:
            st.error(str(e))
    if b2.button("Procurar no OneDrive"):
        with st.spinner("Procurando..."):
            achado = zc.procurar_planilha_onedrive()
        if achado:
            zc.definir_planilha(achado)
            st.rerun()
        else:
            pastas = zc._pastas_onedrive()
            st.warning(f"`{zc.NOME_PLANILHA}` não encontrada em: "
                       + (", ".join(f"`{p}`" for p in pastas) or "nenhuma pasta do OneDrive"))

if not planilha_ok:
    st.error(f"Planilha não encontrada: `{zc.ARQUIVO}`")
    st.stop()

if "onedrive" in zc.ARQUIVO.lower():
    st.caption("Planilha no OneDrive. Evite imprimir com ela aberta em outro computador.")

with st.sidebar:
    st.header("Impressora")

    modos = ["TCP 9100", "HTTP"]
    if zc.win32print is not None:
        modos.append("Windows")
    modo = st.radio("Modo de envio", modos, horizontal=True,
                    help="TCP 9100 = envio RAW direto na porta 9100 (padrão Zebra). "
                         "HTTP = POST em http://IP/pstprnt. Windows = spooler local.")

    if modo == "Windows":
        impressoras = zc.listar_impressoras_windows()
        destino = st.selectbox("Impressora", impressoras) if impressoras else None
    else:
        rede = zc.carregar_impressoras_rede()
        opcoes = {f"{p['nome']} ({p['ip']})": p["ip"] for p in rede}

        def _preencher_ip():
            escolha = st.session_state.atalho
            if escolha in opcoes:
                st.session_state.ip = opcoes[escolha]

        if opcoes:
            st.selectbox("Zebras salvas (atalho)", ["Selecione"] + list(opcoes),
                         key="atalho", on_change=_preencher_ip)

        destino = st.text_input(
            "IP da impressora",
            key="ip",
            placeholder="ex: 7.9.211.116",
            help="Aceita IP, IP:porta ou a URL completa (http://...).",
        ).strip()

        c_teste, c_salvar = st.columns(2)
        if c_teste.button("Testar", disabled=not destino, width="stretch"):
            ok, msg = zc.testar_conexao(destino, modo)
            (st.success if ok else st.error)(msg)

        with st.popover("Salvar IP", disabled=not destino, width="stretch"):
            nome_novo = st.text_input("Nome da Zebra", placeholder="Doca 1")
            if st.button("Salvar") and nome_novo:
                rede = [p for p in rede if p["ip"] != destino]
                rede.append({"nome": nome_novo.strip(), "ip": destino})
                zc.salvar_impressoras_rede(rede)
                st.rerun()

        if rede:
            with st.expander("Gerenciar salvas"):
                for i, p in enumerate(rede):
                    a, b = st.columns([4, 1])
                    a.write(f"{p['nome']} ({p['ip']})")
                    if b.button("Excluir", key=f"del{i}"):
                        rede.pop(i)
                        zc.salvar_impressoras_rede(rede)
                        st.rerun()

    st.divider()
    usuario = st.text_input("Operador", value=getpass.getuser())

aba_imprimir, aba_planilha = st.tabs(["Imprimir", "Planilha"])

with aba_imprimir:
    try:
        ctrl = zc.ler_controle()
    except Exception as e:
        st.error(f"Erro ao ler a planilha: {e}")
        st.stop()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Próximo lote", ctrl["proximo_lote"])
    c2.metric("Último LPN", str(ctrl["ultimo_lpn"]))
    c3.metric("Última qtde", str(ctrl["qtd_ultima"]))
    data = ctrl["data_ultima"]
    c4.metric("Última impressão", data.strftime("%d/%m/%Y %H:%M") if hasattr(data, "strftime") else str(data))
    st.caption(f"Último operador: {ctrl['usuario_ultimo']}")

    st.divider()

    quantidade = st.number_input("Quantidade de etiquetas", min_value=1, max_value=10000, value=1, step=1)

    numero = zc.numero_do_lpn(ctrl["proximo_lote"])
    lpn_final = zc.formatar_lpn(numero + quantidade - 1, ctrl["proximo_lote"])

    st.info(f"**Inicial:** {ctrl['proximo_lote']}   **Final:** {lpn_final}   **Qtde:** {quantidade}  \n"
            f"**Impressora:** {destino or 'informe o IP na barra lateral'}  ({modo})")

    ss = st.session_state
    if "zpl_ativo" not in ss:
        ss.zpl_ativo = zc.carregar_modelo_zpl()
        ss.zpl_texto = ss.zpl_ativo

    def _aplicar_zpl(salvar):
        texto = ss.zpl_texto.strip()
        erros = zc.validar_modelo_zpl(texto)
        if erros:
            ss.zpl_msg = ("erro", erros)
            return
        ss.zpl_ativo = texto
        if salvar:
            zc.salvar_modelo_zpl(texto)
            ss.zpl_msg = ("ok", ["Modelo aplicado e salvo como padrão."])
        else:
            ss.zpl_msg = ("ok", ["Modelo aplicado (só nesta sessão)."])

    def _restaurar_zpl():
        ss.zpl_ativo = zc.ZPL_PADRAO
        ss.zpl_texto = zc.ZPL_PADRAO
        zc.salvar_modelo_zpl(zc.ZPL_PADRAO)
        ss.zpl_msg = ("ok", ["Modelo original restaurado."])

    modelo = ss.zpl_ativo
    erros_zpl = zc.validar_modelo_zpl(modelo)

    with st.expander("ZPL"):
        if modelo != zc.ZPL_PADRAO:
            st.caption("Usando modelo personalizado.")

        with st.form("form_zpl", border=False):
            st.text_area(
                "Modelo do ZPL",
                key="zpl_texto",
                height=120,
                help="Use {LPN} onde entra o número inicial do lote e {QTDE} onde entra a quantidade.",
            )
            f1, f2 = st.columns(2)
            f1.form_submit_button("Aplicar", on_click=_aplicar_zpl, args=(False,), width="stretch")
            f2.form_submit_button("Aplicar e salvar como padrão", on_click=_aplicar_zpl,
                                  args=(True,), type="primary", width="stretch")

        st.button("Restaurar original", on_click=_restaurar_zpl)

        tipo, msgs = ss.pop("zpl_msg", (None, []))
        for m in msgs:
            (st.success if tipo == "ok" else st.error)(m)
        for erro in erros_zpl:
            st.error(erro)

        st.caption("ZPL que será enviado:")
        st.code(zc.gerar_zpl(ctrl["proximo_lote"], quantidade, modelo), language="text")

    def _mm(pontos, dpi):
        return round(pontos * 25.4 / dpi, 1)

    def _br(v):
        return f"{v:.1f}".replace(".", ",")

    if "prev_dpi" not in ss:
        etq = zc.carregar_etiqueta()
        pw, ll = pz.ler_pw_ll(modelo)
        ss.prev_dpi = etq.get("dpi") or 203
        ss.prev_larg = etq.get("largura_mm") or (_mm(pw, ss.prev_dpi) if pw else 63.5)
        ss.prev_alt = etq.get("altura_mm") or (_mm(ll, ss.prev_dpi) if ll else 38.1)

    def _salvar_medidas():
        dados = zc.carregar_etiqueta()
        dados.update({"dpi": ss.prev_dpi, "largura_mm": ss.prev_larg, "altura_mm": ss.prev_alt})
        zc.salvar_etiqueta(dados)

    def _ler_impressora(auto=False):
        ss.prev_lido_para = destino
        try:
            cfg = zc.ler_config_impressora(destino)
        except OSError as e:
            ss.prev_msg = ("erro", f"Não foi possível ler a impressora: {e}")
            return
        if not (cfg["modelo"] or cfg["dpi"] or cfg["largura_pontos"] or cfg["comprimento_pontos"]):
            ss.prev_msg = ("erro", "A impressora conectou, mas não respondeu às consultas. "
                                   "Informe as medidas à mão.")
            ss.prev_resposta = ""
            return
        dpi = cfg["dpi"] or ss.prev_dpi
        leitura = {"ip": destino, "dpi": dpi, "largura_pontos": cfg["largura_pontos"],
                   "comprimento_pontos": cfg["comprimento_pontos"]}
        anterior = zc.carregar_etiqueta()
        mesma_leitura = auto and anterior.get("leitura") == leitura
        if not mesma_leitura:
            ss.prev_dpi = dpi
            if cfg["largura_pontos"]:
                ss.prev_larg = _mm(cfg["largura_pontos"], dpi)
            if cfg["comprimento_pontos"]:
                ss.prev_alt = _mm(cfg["comprimento_pontos"], dpi)
        zc.salvar_etiqueta({"dpi": ss.prev_dpi, "largura_mm": ss.prev_larg,
                            "altura_mm": ss.prev_alt, "leitura": leitura})
        partes = [cfg["modelo"] or "Impressora", f"{dpi} dpi" + ("" if cfg["dpi"] else " (não informado)")]
        if cfg["largura_pontos"]:
            partes.append(f"largura de impressão {cfg['largura_pontos']} pontos "
                          f"({_br(_mm(cfg['largura_pontos'], dpi))} mm)")
        if cfg["comprimento_pontos"]:
            partes.append(f"comprimento da etiqueta {cfg['comprimento_pontos']} pontos "
                          f"({_br(_mm(cfg['comprimento_pontos'], dpi))} mm)")
        tipo = "ok" if cfg["largura_pontos"] and cfg["comprimento_pontos"] else "aviso"
        extra = " Mantidas as medidas ajustadas à mão." if mesma_leitura else ""
        ss.prev_msg = (tipo, ", ".join(partes) + "." + extra)
        ss.prev_resposta = cfg["resposta"]

    if destino and modo != "Windows" and ss.get("prev_lido_para") != destino:
        with st.spinner(f"Lendo a etiqueta configurada em {destino}..."):
            _ler_impressora(auto=True)

    with st.expander("Pré-visualização da etiqueta", expanded=True):
        p1, p2, p3, p4 = st.columns([1, 1, 1, 1.4])
        p1.selectbox("Resolução (dpi)", [152, 203, 300, 600], key="prev_dpi", on_change=_salvar_medidas)
        p2.number_input("Largura (mm)", min_value=10.0, max_value=220.0, step=0.5,
                        key="prev_larg", on_change=_salvar_medidas)
        p3.number_input("Altura (mm)", min_value=5.0, max_value=400.0, step=0.5,
                        key="prev_alt", on_change=_salvar_medidas)
        p4.write("")
        p4.button("Ler da impressora", on_click=_ler_impressora, width="stretch",
                  disabled=not destino or modo == "Windows",
                  help="Consulta a Zebra pela porta 9100 (~HI e ^HH). Não imprime nada.")

        if "prev_msg" in ss:
            tipo, texto = ss.prev_msg
            {"ok": st.success, "aviso": st.warning, "erro": st.error}[tipo](texto)
            if tipo != "erro":
                st.caption("A largura informada pela Zebra é a área de impressão configurada; "
                           "se for maior que a etiqueta, ajuste a largura acima.")
            if ss.get("prev_resposta"):
                with st.popover("Resposta da impressora"):
                    st.code(ss.prev_resposta, language="text")

        dpi = ss.prev_dpi
        larg_pt = round(ss.prev_larg * dpi / 25.4)
        alt_pt = round(ss.prev_alt * dpi / 25.4)
        img, avisos = pz.renderizar(zc.gerar_zpl(ctrl["proximo_lote"], quantidade, modelo), larg_pt, alt_pt)
        escala = min(203 / dpi, 1000 / img.width)
        st.image(img, width=round(img.width * escala))
        st.caption(f"Etiqueta {_br(ss.prev_larg)} x {_br(ss.prev_alt)} mm "
                   f"({larg_pt} x {alt_pt} pontos a {dpi} dpi). Mostra a primeira etiqueta do lote.")
        for aviso in avisos:
            st.warning(aviso)

    confirmar = st.checkbox("Confirmo a impressão do intervalo acima")
    if st.button("Imprimir", type="primary", disabled=not (confirmar and destino) or bool(erros_zpl)):
        try:
            with st.spinner("Enviando para a impressora..."):
                r = zc.imprimir_lote(int(quantidade), modo, destino, usuario, modelo)
            st.success(f"Impresso de {r['inicial']} a {r['final']} ({r['quantidade']} etiquetas). "
                       f"Próximo lote: {r['proximo']}")
        except Exception as e:
            st.error(f"Falha na impressão: {e}")

with aba_planilha:
    try:
        abas = zc.listar_abas()
    except Exception as e:
        st.error(f"Erro ao abrir a planilha: {e}")
        st.stop()

    padrao = abas.index("HISTORICO") if "HISTORICO" in abas else 0
    col_a, col_b = st.columns([3, 1])
    aba = col_a.selectbox("Aba", abas, index=padrao)
    col_b.write("")
    if col_b.button("Recarregar"):
        st.rerun()

    df = zc.ler_aba(aba)
    filtro = st.text_input("Filtrar (texto em qualquer coluna)")
    if filtro:
        mask = df.astype(str).apply(lambda c: c.str.contains(filtro, case=False, na=False)).any(axis=1)
        df = df[mask]

    if aba == "HISTORICO":
        df = df.iloc[::-1]

    st.dataframe(df, width="stretch",hide_index=True)
    st.caption(f"{len(df)} linhas")

    st.download_button(
        "Baixar CSV",
        df.to_csv(index=False, sep=";").encode("utf-8-sig"),
        file_name=f"{aba}.csv",
        mime="text/csv",
    )
