import getpass
import os
import sys

from PySide6.QtCore import (QAbstractTableModel, QObject, QRunnable, QSortFilterProxyModel, Qt,
                            QThreadPool, QTimer, Signal)
from PySide6.QtGui import QFont, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QRadioButton, QScrollArea, QSpinBox, QTableView,
                               QTabWidget, QVBoxLayout, QWidget)

import preview_zpl as pz
import zebra_core as zc


def mm(pontos, dpi):
    return round(pontos * 25.4 / dpi, 1)


def br(v):
    return f"{v:.1f}".replace(".", ",")


class Sinais(QObject):
    ok = Signal(object)
    erro = Signal(str)


class Tarefa(QRunnable):
    def __init__(self, funcao, *args):
        super().__init__()
        self.funcao, self.args, self.sinais = funcao, args, Sinais()

    def run(self):
        try:
            self.sinais.ok.emit(self.funcao(*self.args))
        except Exception as e:
            self.sinais.erro.emit(str(e))


class ModeloTabela(QAbstractTableModel):
    def __init__(self, df):
        super().__init__()
        self.colunas = [str(c) for c in df.columns]
        self.linhas = [[self._texto(v) for v in linha] for linha in df.itertuples(index=False)]

    @staticmethod
    def _texto(v):
        if v is None or (isinstance(v, float) and v != v):
            return ""
        if hasattr(v, "strftime"):
            try:
                return v.strftime("%d/%m/%Y %H:%M")
            except ValueError:
                return ""
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)

    def rowCount(self, parent=None):
        return len(self.linhas)

    def columnCount(self, parent=None):
        return len(self.colunas)

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            return self.linhas[index.row()][index.column()]
        return None

    def headerData(self, secao, orientacao, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientacao == Qt.Horizontal:
            return self.colunas[secao]
        return None


class Janela(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Controle de Impressão INV")
        self.resize(1250, 820)
        self.pool = QThreadPool.globalInstance()
        self.tarefas = set()
        self.ctrl = None
        self.zpl_ativo = zc.carregar_modelo_zpl()
        self.lido_para = None

        self.timer_ip = QTimer(self, singleShot=True, interval=900)
        self.timer_ip.timeout.connect(self.leitura_automatica)

        central = QWidget()
        raiz = QVBoxLayout(central)
        raiz.addLayout(self.montar_barra_planilha())
        corpo = QHBoxLayout()
        corpo.addWidget(self.montar_painel_impressora())
        self.abas = QTabWidget()
        self.abas.addTab(self.montar_aba_imprimir(), "Imprimir")
        self.abas.addTab(self.montar_aba_planilha(), "Planilha")
        corpo.addWidget(self.abas, 1)
        raiz.addLayout(corpo, 1)
        self.setCentralWidget(central)

        self.carregar_medidas()
        self.atualizar_modo()
        self.recarregar_tudo()

    def rodar(self, funcao, args, ao_terminar, ao_falhar):
        t = Tarefa(funcao, *args)
        self.tarefas.add(t)

        def fim_ok(r):
            self.tarefas.discard(t)
            ao_terminar(r)

        def fim_erro(e):
            self.tarefas.discard(t)
            ao_falhar(e)

        t.sinais.ok.connect(fim_ok)
        t.sinais.erro.connect(fim_erro)
        self.pool.start(t)

    def montar_barra_planilha(self):
        h = QHBoxLayout()
        self.lbl_planilha = QLabel()
        self.lbl_planilha.setTextInteractionFlags(Qt.TextSelectableByMouse)
        b_alterar = QPushButton("Escolher planilha...")
        b_alterar.clicked.connect(self.escolher_planilha)
        self.b_procurar = QPushButton("Procurar no OneDrive")
        self.b_procurar.clicked.connect(self.procurar_onedrive)
        h.addWidget(QLabel("<b>Planilha:</b>"))
        h.addWidget(self.lbl_planilha, 1)
        h.addWidget(b_alterar)
        h.addWidget(self.b_procurar)
        return h

    def montar_painel_impressora(self):
        caixa = QGroupBox("Impressora")
        caixa.setFixedWidth(290)
        v = QVBoxLayout(caixa)

        self.radios = {}
        linha_modo = QHBoxLayout()
        modos = ["TCP 9100", "HTTP"] + (["Windows"] if zc.win32print is not None else [])
        for i, m in enumerate(modos):
            r = QRadioButton(m)
            r.setChecked(i == 0)
            r.toggled.connect(self.atualizar_modo)
            self.radios[m] = r
            linha_modo.addWidget(r)
        v.addWidget(QLabel("Modo de envio"))
        v.addLayout(linha_modo)

        self.bloco_rede = QWidget()
        vr = QVBoxLayout(self.bloco_rede)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.addWidget(QLabel("Zebras salvas"))
        self.cb_salvas = QComboBox()
        self.cb_salvas.activated.connect(self.escolher_salva)
        vr.addWidget(self.cb_salvas)
        vr.addWidget(QLabel("IP da impressora"))
        self.ed_ip = QLineEdit()
        self.ed_ip.setPlaceholderText("ex: 7.9.211.116")
        self.ed_ip.textChanged.connect(self.ip_mudou)
        vr.addWidget(self.ed_ip)
        g = QGridLayout()
        self.b_testar = QPushButton("Testar")
        self.b_testar.clicked.connect(self.testar)
        self.b_salvar_ip = QPushButton("Salvar IP")
        self.b_salvar_ip.clicked.connect(self.salvar_ip)
        self.b_excluir_ip = QPushButton("Excluir salva")
        self.b_excluir_ip.clicked.connect(self.excluir_ip)
        g.addWidget(self.b_testar, 0, 0)
        g.addWidget(self.b_salvar_ip, 0, 1)
        g.addWidget(self.b_excluir_ip, 1, 0, 1, 2)
        vr.addLayout(g)
        self.lbl_teste = QLabel()
        self.lbl_teste.setWordWrap(True)
        vr.addWidget(self.lbl_teste)
        v.addWidget(self.bloco_rede)

        self.bloco_windows = QWidget()
        vw = QVBoxLayout(self.bloco_windows)
        vw.setContentsMargins(0, 0, 0, 0)
        vw.addWidget(QLabel("Impressora do Windows"))
        self.cb_windows = QComboBox()
        self.cb_windows.addItems(zc.listar_impressoras_windows())
        self.cb_windows.currentTextChanged.connect(self.atualizar_resumo)
        vw.addWidget(self.cb_windows)
        v.addWidget(self.bloco_windows)

        v.addSpacing(12)
        v.addWidget(QLabel("Operador"))
        self.ed_operador = QLineEdit(getpass.getuser())
        v.addWidget(self.ed_operador)
        v.addStretch(1)

        self.recarregar_salvas()
        return caixa

    def montar_aba_imprimir(self):
        pagina = QWidget()
        v = QVBoxLayout(pagina)

        grade = QGridLayout()
        self.metricas = {}
        for i, (chave, titulo) in enumerate([("proximo", "Próximo lote"), ("ultimo", "Último LPN"),
                                             ("qtd", "Última qtde"), ("data", "Última impressão")]):
            t = QLabel(titulo)
            t.setStyleSheet("color: gray;")
            valor = QLabel("-")
            f = QFont()
            f.setPointSize(16)
            valor.setFont(f)
            valor.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grade.addWidget(t, 0, i)
            grade.addWidget(valor, 1, i)
            self.metricas[chave] = valor
        v.addLayout(grade)
        self.lbl_operador_ult = QLabel()
        self.lbl_operador_ult.setStyleSheet("color: gray;")
        v.addWidget(self.lbl_operador_ult)

        linha_qtd = QHBoxLayout()
        linha_qtd.addWidget(QLabel("Quantidade de etiquetas"))
        self.sp_qtd = QSpinBox()
        self.sp_qtd.setRange(1, 10000)
        self.sp_qtd.valueChanged.connect(self.atualizar_resumo)
        linha_qtd.addWidget(self.sp_qtd)
        linha_qtd.addStretch(1)
        v.addLayout(linha_qtd)

        self.lbl_resumo = QLabel()
        self.lbl_resumo.setStyleSheet("background:#e8f0fb; color:#1f3f6b; padding:8px; border-radius:4px;")
        v.addWidget(self.lbl_resumo)

        caixa_zpl = QGroupBox("ZPL")
        vz = QVBoxLayout(caixa_zpl)
        self.lbl_personalizado = QLabel("Usando modelo personalizado.")
        self.lbl_personalizado.setStyleSheet("color: gray;")
        vz.addWidget(self.lbl_personalizado)
        self.ed_zpl = QPlainTextEdit(self.zpl_ativo)
        self.ed_zpl.setFixedHeight(70)
        self.ed_zpl.setToolTip("Use {LPN} onde entra o número inicial do lote e {QTDE} onde entra a quantidade.")
        vz.addWidget(self.ed_zpl)
        hz = QHBoxLayout()
        for texto, func in [("Aplicar", lambda: self.aplicar_zpl(False)),
                            ("Aplicar e salvar como padrão", lambda: self.aplicar_zpl(True)),
                            ("Restaurar original", self.restaurar_zpl)]:
            b = QPushButton(texto)
            b.clicked.connect(func)
            hz.addWidget(b)
        vz.addLayout(hz)
        self.lbl_zpl_msg = QLabel()
        self.lbl_zpl_msg.setWordWrap(True)
        vz.addWidget(self.lbl_zpl_msg)
        vz.addWidget(QLabel("ZPL que será enviado:"))
        self.lbl_zpl_final = QLabel()
        self.lbl_zpl_final.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_zpl_final.setWordWrap(True)
        self.lbl_zpl_final.setStyleSheet("font-family: Consolas, monospace; background:#f4f4f4; color:#222;"
                                         " padding:6px;")
        vz.addWidget(self.lbl_zpl_final)
        v.addWidget(caixa_zpl)

        caixa_prev = QGroupBox("Pré-visualização da etiqueta")
        vp = QVBoxLayout(caixa_prev)
        form = QHBoxLayout()
        self.cb_dpi = QComboBox()
        self.cb_dpi.addItems(["152", "203", "300", "600"])
        self.sp_larg = QDoubleSpinBox(decimals=1, minimum=10, maximum=220, singleStep=0.5, suffix=" mm")
        self.sp_alt = QDoubleSpinBox(decimals=1, minimum=5, maximum=400, singleStep=0.5, suffix=" mm")
        for rotulo, w in [("Resolução (dpi)", self.cb_dpi), ("Largura", self.sp_larg), ("Altura", self.sp_alt)]:
            form.addWidget(QLabel(rotulo))
            form.addWidget(w)
        self.b_ler = QPushButton("Ler da impressora")
        self.b_ler.setToolTip("Consulta a Zebra pela porta 9100 (~HI e ^HH). Não imprime nada.")
        self.b_ler.clicked.connect(lambda: self.ler_impressora(auto=False))
        form.addWidget(self.b_ler)
        form.addStretch(1)
        vp.addLayout(form)
        self.lbl_leitura = QLabel()
        self.lbl_leitura.setWordWrap(True)
        vp.addWidget(self.lbl_leitura)
        self.lbl_imagem = QLabel()
        self.lbl_imagem.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        vp.addWidget(self.lbl_imagem)
        self.lbl_legenda = QLabel()
        self.lbl_legenda.setStyleSheet("color: gray;")
        vp.addWidget(self.lbl_legenda)
        self.lbl_avisos = QLabel()
        self.lbl_avisos.setWordWrap(True)
        self.lbl_avisos.setStyleSheet("color: #a15c00;")
        vp.addWidget(self.lbl_avisos)
        v.addWidget(caixa_prev)

        self.cb_dpi.currentTextChanged.connect(self.medidas_mudaram)
        self.sp_larg.valueChanged.connect(self.medidas_mudaram)
        self.sp_alt.valueChanged.connect(self.medidas_mudaram)

        linha_imp = QHBoxLayout()
        self.ck_confirma = QCheckBox("Confirmo a impressão do intervalo acima")
        self.ck_confirma.toggled.connect(self.atualizar_botao_imprimir)
        self.b_imprimir = QPushButton("Imprimir")
        self.b_imprimir.setMinimumWidth(160)
        self.b_imprimir.setStyleSheet("QPushButton:enabled { background:#c62828; color:white; font-weight:bold; padding:6px; }")
        self.b_imprimir.clicked.connect(self.imprimir)
        linha_imp.addWidget(self.ck_confirma)
        linha_imp.addStretch(1)
        linha_imp.addWidget(self.b_imprimir)
        v.addLayout(linha_imp)
        self.lbl_resultado = QLabel()
        self.lbl_resultado.setWordWrap(True)
        v.addWidget(self.lbl_resultado)
        v.addStretch(1)

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setWidget(pagina)
        return rolagem

    def montar_aba_planilha(self):
        pagina = QWidget()
        v = QVBoxLayout(pagina)
        h = QHBoxLayout()
        h.addWidget(QLabel("Aba"))
        self.cb_aba = QComboBox()
        self.cb_aba.currentTextChanged.connect(self.carregar_aba)
        h.addWidget(self.cb_aba, 1)
        b = QPushButton("Recarregar")
        b.clicked.connect(self.recarregar_tudo)
        h.addWidget(b)
        v.addLayout(h)
        self.ed_filtro = QLineEdit()
        self.ed_filtro.setPlaceholderText("Filtrar (texto em qualquer coluna)")
        v.addWidget(self.ed_filtro)
        self.tabela = QTableView()
        self.tabela.setSortingEnabled(True)
        self.tabela.setAlternatingRowColors(True)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.tabela.setModel(self.proxy)
        self.ed_filtro.textChanged.connect(self.filtrar)
        v.addWidget(self.tabela, 1)
        rodape = QHBoxLayout()
        self.lbl_linhas = QLabel()
        rodape.addWidget(self.lbl_linhas)
        rodape.addStretch(1)
        b_csv = QPushButton("Exportar CSV...")
        b_csv.clicked.connect(self.exportar_csv)
        rodape.addWidget(b_csv)
        v.addLayout(rodape)
        self.df_atual = None
        return pagina

    def modo(self):
        return next(m for m, r in self.radios.items() if r.isChecked())

    def destino(self):
        if self.modo() == "Windows":
            return self.cb_windows.currentText()
        return self.ed_ip.text().strip()

    def planilha_ok(self):
        return os.path.isfile(zc.ARQUIVO)

    def recarregar_tudo(self):
        self.lbl_planilha.setText(zc.ARQUIVO)
        ok = self.planilha_ok()
        self.lbl_planilha.setStyleSheet("" if ok else "color:#c62828;")
        if not ok:
            self.lbl_planilha.setText(f"{zc.ARQUIVO}  (não encontrada)")
            self.ctrl = None
            self.cb_aba.clear()
        else:
            try:
                self.ctrl = zc.ler_controle()
            except Exception as e:
                self.ctrl = None
                self.lbl_resultado.setText(f"<span style='color:#c62828'>Erro ao ler a planilha: {e}</span>")
            atual = self.cb_aba.currentText()
            try:
                abas = zc.listar_abas()
            except Exception:
                abas = []
            self.cb_aba.blockSignals(True)
            self.cb_aba.clear()
            self.cb_aba.addItems(abas)
            alvo = atual if atual in abas else ("HISTORICO" if "HISTORICO" in abas else (abas[0] if abas else ""))
            self.cb_aba.setCurrentText(alvo)
            self.cb_aba.blockSignals(False)
            self.carregar_aba(alvo)
        self.mostrar_controle()

    def mostrar_controle(self):
        c = self.ctrl
        if not c:
            for w in self.metricas.values():
                w.setText("-")
            self.lbl_operador_ult.setText("")
        else:
            self.metricas["proximo"].setText(c["proximo_lote"])
            self.metricas["ultimo"].setText(str(c["ultimo_lpn"]))
            self.metricas["qtd"].setText(str(c["qtd_ultima"]))
            d = c["data_ultima"]
            self.metricas["data"].setText(d.strftime("%d/%m/%Y %H:%M") if hasattr(d, "strftime") else str(d))
            self.lbl_operador_ult.setText(f"Último operador: {c['usuario_ultimo']}")
        self.atualizar_resumo()

    def atualizar_resumo(self):
        if not self.ctrl:
            self.lbl_resumo.setText("Planilha não carregada.")
            self.lbl_zpl_final.setText("")
            self.lbl_imagem.clear()
            self.atualizar_botao_imprimir()
            return
        lote, qtd = self.ctrl["proximo_lote"], self.sp_qtd.value()
        final = zc.formatar_lpn(zc.numero_do_lpn(lote) + qtd - 1, lote)
        dest = self.destino() or "informe o IP ao lado"
        self.lbl_resumo.setText(f"<b>Inicial:</b> {lote} &nbsp;&nbsp; <b>Final:</b> {final} &nbsp;&nbsp; "
                                f"<b>Qtde:</b> {qtd}<br><b>Impressora:</b> {dest} ({self.modo()})")
        self.lbl_personalizado.setVisible(self.zpl_ativo != zc.ZPL_PADRAO)
        self.lbl_zpl_final.setText(zc.gerar_zpl(lote, qtd, self.zpl_ativo))
        self.desenhar_previa()
        self.atualizar_botao_imprimir()

    def atualizar_botao_imprimir(self):
        pode = (self.ctrl is not None and bool(self.destino()) and self.ck_confirma.isChecked()
                and not zc.validar_modelo_zpl(self.zpl_ativo))
        self.b_imprimir.setEnabled(pode)

    def carregar_medidas(self):
        etq = zc.carregar_etiqueta()
        pw, ll = pz.ler_pw_ll(self.zpl_ativo)
        dpi = etq.get("dpi") or 203
        for w in (self.cb_dpi, self.sp_larg, self.sp_alt):
            w.blockSignals(True)
        self.cb_dpi.setCurrentText(str(dpi))
        self.sp_larg.setValue(etq.get("largura_mm") or (mm(pw, dpi) if pw else 63.5))
        self.sp_alt.setValue(etq.get("altura_mm") or (mm(ll, dpi) if ll else 38.1))
        for w in (self.cb_dpi, self.sp_larg, self.sp_alt):
            w.blockSignals(False)

    def medidas_mudaram(self):
        dados = zc.carregar_etiqueta()
        dados.update({"dpi": int(self.cb_dpi.currentText()), "largura_mm": self.sp_larg.value(),
                      "altura_mm": self.sp_alt.value()})
        zc.salvar_etiqueta(dados)
        self.desenhar_previa()

    def desenhar_previa(self):
        if not self.ctrl:
            return
        dpi = int(self.cb_dpi.currentText())
        larg = round(self.sp_larg.value() * dpi / 25.4)
        alt = round(self.sp_alt.value() * dpi / 25.4)
        zpl = zc.gerar_zpl(self.ctrl["proximo_lote"], self.sp_qtd.value(), self.zpl_ativo)
        img, avisos = pz.renderizar(zpl, larg, alt)
        img = img.convert("RGB")
        qimg = QImage(img.tobytes("raw", "RGB"), img.width, img.height, 3 * img.width, QImage.Format_RGB888).copy()
        pix = QPixmap.fromImage(qimg)
        escala = 203 / dpi
        if img.width * escala > 1000:
            escala = 1000 / img.width
        if abs(escala - 1) > 0.01:
            pix = pix.scaledToWidth(round(img.width * escala), Qt.SmoothTransformation)
        self.lbl_imagem.setPixmap(pix)
        self.lbl_legenda.setText(f"Etiqueta {br(self.sp_larg.value())} x {br(self.sp_alt.value())} mm "
                                 f"({larg} x {alt} pontos a {dpi} dpi). Mostra a primeira etiqueta do lote.")
        self.lbl_avisos.setText("<br>".join(avisos))

    def aplicar_zpl(self, salvar):
        texto = self.ed_zpl.toPlainText().strip()
        erros = zc.validar_modelo_zpl(texto)
        if erros:
            self.lbl_zpl_msg.setText("<span style='color:#c62828'>" + "<br>".join(erros) + "</span>")
            return
        self.zpl_ativo = texto
        if salvar:
            zc.salvar_modelo_zpl(texto)
            msg = "Modelo aplicado e salvo como padrão."
        else:
            msg = "Modelo aplicado (só enquanto o programa estiver aberto)."
        self.lbl_zpl_msg.setText(f"<span style='color:#2e7d32'>{msg}</span>")
        self.atualizar_resumo()

    def restaurar_zpl(self):
        self.zpl_ativo = zc.ZPL_PADRAO
        self.ed_zpl.setPlainText(zc.ZPL_PADRAO)
        zc.salvar_modelo_zpl(zc.ZPL_PADRAO)
        self.lbl_zpl_msg.setText("<span style='color:#2e7d32'>Modelo original restaurado.</span>")
        self.atualizar_resumo()

    def atualizar_modo(self):
        windows = self.modo() == "Windows"
        self.bloco_rede.setVisible(not windows)
        self.bloco_windows.setVisible(windows)
        self.atualizar_estado_ip()
        self.atualizar_resumo()

    def atualizar_estado_ip(self):
        tem_ip = bool(self.ed_ip.text().strip())
        self.b_testar.setEnabled(tem_ip)
        self.b_salvar_ip.setEnabled(tem_ip)
        self.b_excluir_ip.setEnabled(self.cb_salvas.currentIndex() > 0)
        self.b_ler.setEnabled(tem_ip and self.modo() != "Windows")

    def ip_mudou(self):
        self.lbl_teste.setText("")
        self.atualizar_estado_ip()
        self.atualizar_resumo()
        self.timer_ip.start()

    def recarregar_salvas(self):
        self.salvas = zc.carregar_impressoras_rede()
        self.cb_salvas.clear()
        self.cb_salvas.addItem("Selecione")
        for p in self.salvas:
            self.cb_salvas.addItem(f"{p['nome']} ({p['ip']})", p["ip"])

    def escolher_salva(self, i):
        if i > 0:
            self.ed_ip.setText(self.cb_salvas.itemData(i))
        self.atualizar_estado_ip()

    def salvar_ip(self):
        ip = self.ed_ip.text().strip()
        nome, ok = QInputDialog.getText(self, "Salvar IP", f"Nome para a Zebra {ip}:")
        if ok and nome.strip():
            lista = [p for p in zc.carregar_impressoras_rede() if p["ip"] != ip]
            lista.append({"nome": nome.strip(), "ip": ip})
            zc.salvar_impressoras_rede(lista)
            self.recarregar_salvas()
            self.cb_salvas.setCurrentIndex(self.cb_salvas.count() - 1)
            self.atualizar_estado_ip()

    def excluir_ip(self):
        i = self.cb_salvas.currentIndex()
        if i <= 0:
            return
        p = self.salvas[i - 1]
        if QMessageBox.question(self, "Excluir", f"Excluir a Zebra salva \"{p['nome']}\" ({p['ip']})?") \
                == QMessageBox.Yes:
            zc.salvar_impressoras_rede([x for x in self.salvas if x is not p])
            self.recarregar_salvas()
            self.atualizar_estado_ip()

    def testar(self):
        dest, modo = self.destino(), self.modo()
        self.b_testar.setEnabled(False)
        self.lbl_teste.setText("Testando...")

        def ok(r):
            sucesso, msg = r
            cor = "#2e7d32" if sucesso else "#c62828"
            self.lbl_teste.setText(f"<span style='color:{cor}'>{msg}</span>")
            self.atualizar_estado_ip()

        def erro(e):
            self.lbl_teste.setText(f"<span style='color:#c62828'>{e}</span>")
            self.atualizar_estado_ip()

        self.rodar(zc.testar_conexao, (dest, modo), ok, erro)

    def leitura_automatica(self):
        dest = self.destino()
        if dest and self.modo() != "Windows" and dest != self.lido_para:
            self.ler_impressora(auto=True)

    def ler_impressora(self, auto):
        dest = self.destino()
        if not dest:
            return
        self.lido_para = dest
        self.b_ler.setEnabled(False)
        self.lbl_leitura.setText(f"Lendo a etiqueta configurada em {dest}...")

        def ok(cfg):
            self.atualizar_estado_ip()
            if dest != self.destino():
                return
            if not (cfg["modelo"] or cfg["dpi"] or cfg["largura_pontos"] or cfg["comprimento_pontos"]):
                self.lbl_leitura.setText("<span style='color:#c62828'>A impressora conectou, mas não respondeu "
                                         "às consultas. Informe as medidas à mão.</span>")
                return
            dpi = cfg["dpi"] or int(self.cb_dpi.currentText())
            leitura = {"ip": dest, "dpi": dpi, "largura_pontos": cfg["largura_pontos"],
                       "comprimento_pontos": cfg["comprimento_pontos"]}
            mesma = auto and zc.carregar_etiqueta().get("leitura") == leitura
            for w in (self.cb_dpi, self.sp_larg, self.sp_alt):
                w.blockSignals(True)
            if not mesma:
                self.cb_dpi.setCurrentText(str(dpi))
                if cfg["largura_pontos"]:
                    self.sp_larg.setValue(mm(cfg["largura_pontos"], dpi))
                if cfg["comprimento_pontos"]:
                    self.sp_alt.setValue(mm(cfg["comprimento_pontos"], dpi))
            for w in (self.cb_dpi, self.sp_larg, self.sp_alt):
                w.blockSignals(False)
            zc.salvar_etiqueta({"dpi": int(self.cb_dpi.currentText()), "largura_mm": self.sp_larg.value(),
                                "altura_mm": self.sp_alt.value(), "leitura": leitura})
            partes = [cfg["modelo"] or "Impressora", f"{dpi} dpi" + ("" if cfg["dpi"] else " (não informado)")]
            if cfg["largura_pontos"]:
                partes.append(f"largura de impressão {cfg['largura_pontos']} pontos "
                              f"({br(mm(cfg['largura_pontos'], dpi))} mm)")
            if cfg["comprimento_pontos"]:
                partes.append(f"comprimento da etiqueta {cfg['comprimento_pontos']} pontos "
                              f"({br(mm(cfg['comprimento_pontos'], dpi))} mm)")
            texto = ", ".join(partes) + "." + (" Mantidas as medidas ajustadas à mão." if mesma else "")
            cor = "#2e7d32" if cfg["largura_pontos"] and cfg["comprimento_pontos"] else "#a15c00"
            self.lbl_leitura.setText(f"<span style='color:{cor}'>{texto}</span><br>"
                                     "<span style='color:gray'>A largura informada pela Zebra é a área de impressão "
                                     "configurada; se for maior que a etiqueta, ajuste a largura.</span>")
            self.lbl_leitura.setToolTip(cfg["resposta"])
            self.desenhar_previa()

        def erro(e):
            self.atualizar_estado_ip()
            if dest == self.destino():
                self.lbl_leitura.setText(f"<span style='color:#c62828'>Não foi possível ler a impressora: {e}</span>")

        self.rodar(zc.ler_config_impressora, (dest,), ok, erro)

    def imprimir(self):
        if not self.ctrl:
            return
        qtd, modo, dest = self.sp_qtd.value(), self.modo(), self.destino()
        operador = self.ed_operador.text().strip() or getpass.getuser()
        self.b_imprimir.setEnabled(False)
        self.lbl_resultado.setText("Enviando para a impressora...")

        def ok(r):
            self.ck_confirma.setChecked(False)
            self.lbl_resultado.setText(f"<span style='color:#2e7d32'>Impresso de {r['inicial']} a {r['final']} "
                                       f"({r['quantidade']} etiquetas). Próximo lote: {r['proximo']}</span>")
            self.recarregar_tudo()

        def erro(e):
            self.lbl_resultado.setText(f"<span style='color:#c62828'>Falha na impressão: {e}</span>")
            self.recarregar_tudo()

        self.rodar(zc.imprimir_lote, (qtd, modo, dest, operador, self.zpl_ativo), ok, erro)

    def carregar_aba(self, nome):
        if not nome or not self.planilha_ok():
            self.proxy.setSourceModel(None)
            self.lbl_linhas.setText("")
            return
        try:
            df = zc.ler_aba(nome)
        except Exception as e:
            self.lbl_linhas.setText(f"Erro ao ler a aba: {e}")
            return
        if nome == "HISTORICO":
            df = df.iloc[::-1]
        self.df_atual = df
        self.proxy.setSourceModel(ModeloTabela(df))
        self.tabela.resizeColumnsToContents()
        self.filtrar()

    def filtrar(self):
        self.proxy.setFilterFixedString(self.ed_filtro.text())
        self.lbl_linhas.setText(f"{self.proxy.rowCount()} linhas")

    def exportar_csv(self):
        if self.df_atual is None:
            return
        nome = self.cb_aba.currentText() or "planilha"
        caminho, _ = QFileDialog.getSaveFileName(self, "Exportar CSV", f"{nome}.csv", "CSV (*.csv)")
        if not caminho:
            return
        df = self.df_atual
        filtro = self.ed_filtro.text()
        if filtro:
            mask = df.astype(str).apply(lambda c: c.str.contains(filtro, case=False, na=False, regex=False)).any(axis=1)
            df = df[mask]
        df.to_csv(caminho, index=False, sep=";", encoding="utf-8-sig")
        self.lbl_linhas.setText(f"{self.proxy.rowCount()} linhas. Exportado para {caminho}")

    def escolher_planilha(self):
        inicio = os.path.dirname(zc.ARQUIVO) if zc.ARQUIVO else ""
        caminho, _ = QFileDialog.getOpenFileName(self, "Escolher planilha", inicio, "Excel (*.xlsm *.xlsx)")
        if caminho:
            try:
                zc.definir_planilha(os.path.normpath(caminho))
            except FileNotFoundError as e:
                QMessageBox.warning(self, "Planilha", str(e))
            self.recarregar_tudo()

    def procurar_onedrive(self):
        self.b_procurar.setEnabled(False)
        self.b_procurar.setText("Procurando...")

        def ok(achado):
            self.b_procurar.setEnabled(True)
            self.b_procurar.setText("Procurar no OneDrive")
            if achado:
                zc.definir_planilha(achado)
                self.recarregar_tudo()
            else:
                pastas = zc._pastas_onedrive()
                QMessageBox.information(self, "OneDrive", f"{zc.NOME_PLANILHA} não encontrada em:\n"
                                        + ("\n".join(pastas) or "nenhuma pasta do OneDrive"))

        def erro(e):
            self.b_procurar.setEnabled(True)
            self.b_procurar.setText("Procurar no OneDrive")
            QMessageBox.warning(self, "OneDrive", e)

        self.rodar(zc.procurar_planilha_onedrive, (), ok, erro)


def main():
    app = QApplication(sys.argv)
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    janela = Janela()
    janela.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
