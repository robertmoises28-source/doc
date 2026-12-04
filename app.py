import customtkinter as ctk
from tkinter import filedialog, messagebox
import tkinter as tk
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT
from datetime import datetime
from PIL import Image as PILImage, ImageOps
import math
import os
import re

# Configuração Visual Futurista
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

# Credenciais de Acesso
USUARIO_VALIDO = "charlie"
SENHA_VALIDA = "102030"

# Dados Exatos do Contratado (Detetive Particular)
DADOS_CONTRATADO = {
    "sigla": "A.I.C",
    "nome_fantasia": "A.I.C - Agência de Investigação Charlie",
    "responsavel": "Robert Moisés Eduardo da Silva",
    "cpf": "333.356.558-77",
    "inscricao_municipal": "687906",
    "telefone": "(19) 99025-6320",
    "pix_padrao": "19989317739",
    "email": "charlie.investigacaosp@gmail.com"
}

# Textos específicos por módulo (Contratos - Cláusula 1ª)
MODULOS_OBJETO = {
    "Trabalhista": (
        "diligências técnicas de investigação privada em âmbito trabalhista, incluindo acompanhamento "
        "de campo (campana), verificação de atividades laborais paralelas, constatação de concorrência "
        "desleal, desvio de conduta ou comprovação de aptidão física"
    ),
    "Conjugal": (
        "acompanhamento discreto de natureza conjugal/familiar, monitoramento de rotina e registro "
        "fotográfico e videográfico em locais públicos ou de acesso público, visando esclarecer dúvidas "
        "sobre conduta e fidelidade"
    ),
    "Paradeiro de Pessoas e Bens": (
        "diligências de inteligência e campo para localização de pessoas desaparecidas, devedores, "
        "testemunhas ou bens móveis e veículos, mediante cruzamento de fontes abertas e verificação "
        "presencial de endereços"
    ),
    "Antecedentes Criminais": (
        "levantamento documental e pesquisa de histórico jurídico e criminal em bases públicas estaduais "
        "e federais, análise de processos judiciais, certidões e verificação de idoneidade cadastral"
    ),
    "Investigação Social": (
        "sindicância e investigação social (Due Diligence pessoal), abrangendo verificação de histórico "
        "profissional, reputação social, confirmação de endereço residencial, vínculos societários e "
        "análise comportamental em fontes abertas"
    )
}

# Síntese inicial editável por módulo (Relatórios)
MODULOS_RELATORIO = {
    "Trabalhista": (
        "No período indicado na ficha técnica, foram executadas diligências externas de observação "
        "sistemática e registro factual em vias públicas e locais de acesso público, com o objetivo "
        "de verificar as atividades desempenhadas pelo(a) investigado(a), consignando objetivamente "
        "horários, deslocamentos e condutas observadas, sem juízo de valor ou inferência subjetiva."
    ),
    "Conjugal": (
        "No período indicado na ficha técnica, foram realizadas diligências discretas de acompanhamento "
        "de rotina em locais públicos ou de acesso público, registrando-se cronologicamente os "
        "deslocamentos e fatos objetivamente presenciados."
    ),
    "Paradeiro de Pessoas e Bens": (
        "No período indicado na ficha técnica, foram conduzidas diligências de campo e consultas em "
        "fontes abertas de acesso público visando à localização e confirmação de endereço do alvo ou bem."
    ),
    "Antecedentes Criminais": (
        "Consolidação técnica e documental das pesquisas efetuadas em bases públicas estaduais e "
        "federais de acesso irrestrito, apresentando os registros objetivos apurados no período."
    ),
    "Investigação Social": (
        "Levantamento objetivo de dados cadastrais, vínculos públicos e verificações presenciais em "
        "espaços públicos, elaborado sob rigorosa neutralidade técnica e conformidade legal."
    )
}

MESES_PT = {
    1: "janeiro", 2: "fevereiro", 3: "março", 4: "abril",
    5: "maio", 6: "junho", 7: "julho", 8: "agosto",
    9: "setembro", 10: "outubro", 11: "novembro", 12: "dezembro"
}


def _interpolar_cor_hex(cor_inicio: str, cor_fim: str, t: float) -> str:
    """Interpola linearmente duas cores hexadecimais no intervalo [0.0, 1.0]."""
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = int(cor_inicio[1:3], 16), int(cor_inicio[3:5], 16), int(cor_inicio[5:7], 16)
    r2, g2, b2 = int(cor_fim[1:3], 16), int(cor_fim[3:5], 16), int(cor_fim[5:7], 16)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def _formatar_prazo(prazo_str: str, tipo_prazo: str) -> str:
    """Normaliza o texto do prazo para evitar repetição como '5 dias dias úteis'."""
    limpo = re.sub(r"\s+", " ", (prazo_str or "").strip())
    if not limpo:
        return f"____ (________) {tipo_prazo}"
    sem_dia_final = re.sub(r"\bdias?\b\s*$", "", limpo, flags=re.IGNORECASE).strip()
    base = sem_dia_final if sem_dia_final else limpo
    return f"{base} {tipo_prazo}"


class AlvoAnimadoLaranja(tk.Canvas):
    """Alvo tático futurista em laranja com ondas expandindo de dentro para fora em loop infinito."""

    def __init__(self, master, size=76, bg_color="#131B2E", fps_ms=33, **kwargs):
        super().__init__(
            master,
            width=size,
            height=size,
            bg=bg_color,
            highlightthickness=0,
            bd=0,
            **kwargs
        )
        self.size = size
        self.bg_color = bg_color
        self.fps_ms = fps_ms
        self.cx = size / 2.0
        self.cy = size / 2.0
        self.raio_min = size * 0.09
        self.raio_max = size * 0.45
        self.num_ondas = 3
        self.fase = 0.0
        self._after_id = None
        self._ativo = False

        self.cor_brilho = "#FF8C1A"
        self.cor_forte = "#FF5500"
        self.cor_suave = "#FFAA44"

    def iniciar(self):
        self._ativo = True
        if self._after_id is None:
            self._animar()

    def parar(self):
        self._ativo = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _animar(self):
        if not self._ativo:
            self._after_id = None
            return

        self.fase = (self.fase + 0.024) % 1.0
        self._desenhar_frame()
        self._after_id = self.after(self.fps_ms, self._animar)

    def _desenhar_frame(self):
        self.delete("all")
        cx, cy = self.cx, self.cy

        anel_fixo_r = self.raio_max
        self.create_oval(
            cx - anel_fixo_r, cy - anel_fixo_r,
            cx + anel_fixo_r, cy + anel_fixo_r,
            outline=_interpolar_cor_hex(self.bg_color, self.cor_forte, 0.35),
            width=1
        )

        gap_centro = self.raio_min * 1.25
        ponta_mira = self.raio_max + 3.0
        cor_reticulo = _interpolar_cor_hex(self.bg_color, self.cor_brilho, 0.55)

        self.create_line(cx - ponta_mira, cy, cx - gap_centro, cy, fill=cor_reticulo, width=1)
        self.create_line(cx + gap_centro, cy, cx + ponta_mira, cy, fill=cor_reticulo, width=1)
        self.create_line(cx, cy - ponta_mira, cx, cy - gap_centro, fill=cor_reticulo, width=1)
        self.create_line(cx, cy + gap_centro, cx, cy + ponta_mira, fill=cor_reticulo, width=1)

        for i in range(self.num_ondas):
            progresso = (self.fase + (i / self.num_ondas)) % 1.0
            suave = 1.0 - ((1.0 - progresso) ** 1.6)
            raio_atual = self.raio_min + (self.raio_max - self.raio_min) * suave

            intensidade = (1.0 - progresso) ** 1.25
            cor_onda = _interpolar_cor_hex(self.bg_color, self.cor_brilho, intensidade)
            espessura = 2.0 if progresso < 0.35 else 1.2

            self.create_oval(
                cx - raio_atual, cy - raio_atual,
                cx + raio_atual, cy + raio_atual,
                outline=cor_onda,
                width=espessura
            )

        pulso = 0.75 + 0.25 * math.sin(self.fase * 2.0 * math.pi)
        r_nucleo = max(2.5, (self.size * 0.06) * pulso)
        self.create_oval(
            cx - r_nucleo, cy - r_nucleo,
            cx + r_nucleo, cy + r_nucleo,
            fill=self.cor_suave,
            outline=self.cor_forte,
            width=1
        )


class TelaLogin(ctk.CTk):
    """Tela de autenticação futurista antes de abrir o sistema principal."""

    def __init__(self):
        super().__init__()

        self.title("A.I.C // ACESSO RESTRITO")
        self.geometry("420x470")
        self.resizable(False, False)
        self.configure(fg_color="#0B0F19")
        self.autenticado = False

        self.update_idletasks()
        x = (self.winfo_screenwidth() // 2) - (420 // 2)
        y = (self.winfo_screenheight() // 2) - (470 // 2)
        self.geometry(f"420x470+{x}+{y}")

        self._construir_interface()
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)

    def _ao_fechar(self):
        if hasattr(self, "alvo_login"):
            self.alvo_login.parar()
        self.destroy()

    def _construir_interface(self):
        card = ctk.CTkFrame(
            self,
            fg_color="#131B2E",
            corner_radius=12,
            border_width=1,
            border_color="#1E293B"
        )
        card.pack(fill="both", expand=True, padx=24, pady=24)

        self.alvo_login = AlvoAnimadoLaranja(card, size=68, bg_color="#131B2E")
        self.alvo_login.pack(pady=(22, 6))
        self.alvo_login.iniciar()

        ctk.CTkLabel(
            card,
            text="A.I.C // LOGIN",
            font=ctk.CTkFont(family="Consolas", size=22, weight="bold"),
            text_color="#00F0FF"
        ).pack(pady=(2, 0))

        ctk.CTkLabel(
            card,
            text="AGÊNCIA DE INVESTIGAÇÃO CHARLIE",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#94A3B8"
        ).pack(pady=(0, 18))

        self.entry_usuario = ctk.CTkEntry(
            card,
            placeholder_text="Usuário",
            height=38,
            fg_color="#0B0F19",
            border_color="#334155",
            text_color="#E2E8F0"
        )
        self.entry_usuario.pack(fill="x", padx=28, pady=(0, 12))
        self.entry_usuario.focus()

        self.entry_senha = ctk.CTkEntry(
            card,
            placeholder_text="Senha",
            show="*",
            height=38,
            fg_color="#0B0F19",
            border_color="#334155",
            text_color="#E2E8F0"
        )
        self.entry_senha.pack(fill="x", padx=28, pady=(0, 8))

        self.lbl_erro = ctk.CTkLabel(
            card,
            text="",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#FF5555"
        )
        self.lbl_erro.pack(pady=(0, 8))

        ctk.CTkButton(
            card,
            text="[ ACESSAR SISTEMA ]",
            height=42,
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
            fg_color="#00F0FF",
            text_color="#0B0F19",
            hover_color="#00C4D4",
            command=self._verificar_login
        ).pack(fill="x", padx=28, pady=(4, 16))

        self.bind("<Return>", lambda event: self._verificar_login())

    def _verificar_login(self):
        usuario = self.entry_usuario.get().strip()
        senha = self.entry_senha.get().strip()

        if usuario == USUARIO_VALIDO and senha == SENHA_VALIDA:
            self.autenticado = True
            self._ao_fechar()
        else:
            self.lbl_erro.configure(text="Usuário ou senha incorretos.")
            self.entry_senha.delete(0, "end")


class NumeredCanvas(canvas.Canvas):
    """Canvas personalizado para cabeçalho institucional e rodapé legal em todas as páginas."""
    def __init__(self, *args, agencia_info=None, tipo_doc="DOCUMENTO", protocolo="", incluir_cabecalho_todas=False, left_margin=36, right_margin=36, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self.agencia_info = agencia_info or DADOS_CONTRATADO
        self.tipo_doc = tipo_doc
        self.protocolo = protocolo
        self.incluir_cabecalho_todas = incluir_cabecalho_todas
        self.left_margin = left_margin
        self.right_margin = right_margin

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_header_footer(num_pages)
            super().showPage()
        super().save()

    def draw_header_footer(self, page_count):
        self.saveState()
        width, height = A4
        x_esq = self.left_margin
        x_dir = width - self.right_margin

        if self.incluir_cabecalho_todas:
            top_y = height - 24
            self.setFillColor(colors.HexColor("#0F172A"))
            self.rect(x_esq, top_y + 11, x_dir - x_esq, 2.5, fill=1, stroke=0)

            nome_agencia = self.agencia_info["nome_fantasia"].upper()
            sigla_agencia = self.agencia_info["sigla"].upper()
            titulo_cab = (
                nome_agencia
                if nome_agencia.startswith(sigla_agencia)
                else f"{sigla_agencia} — {nome_agencia}"
            )

            self.setFont("Helvetica-Bold", 10)
            self.setFillColor(colors.HexColor("#0F172A"))
            self.drawString(x_esq, top_y - 1, titulo_cab)

            if self.protocolo:
                self.setFont("Helvetica-Bold", 7.8)
                self.setFillColor(colors.HexColor("#334155"))
                self.drawRightString(x_dir, top_y - 1, f"PROTOCOLO: {self.protocolo}")

            self.setFont("Helvetica", 7.8)
            self.setFillColor(colors.HexColor("#475569"))
            self.drawString(
                x_esq, top_y - 12,
                f"Investigação Particular Profissional • Tel: {self.agencia_info['telefone']} • E-mail: {self.agencia_info['email']}"
            )

            self.setStrokeColor(colors.HexColor("#94A3B8"))
            self.setLineWidth(0.7)
            self.line(x_esq, top_y - 17, x_dir, top_y - 17)

        self.setStrokeColor(colors.HexColor("#94A3B8"))
        self.setLineWidth(0.6)
        self.line(x_esq, 32, x_dir, 32)

        self.setFont("Helvetica", 7.2)
        self.setFillColor(colors.HexColor("#334155"))
        if self.incluir_cabecalho_todas:
            rodape_texto = (
                f"{self.agencia_info['nome_fantasia']} | Base Legal: Lei nº 13.432/2017 e LGPD (Lei nº 13.709/2018) | Sigilo Profissional"
            )
        else:
            rodape_texto = (
                f"{self.agencia_info['nome_fantasia']} | {self.agencia_info['telefone']} | {self.tipo_doc} - Documento Confidencial"
            )

        self.drawString(x_esq, 20, rodape_texto)
        self.setFont("Helvetica-Bold", 7.3)
        self.drawRightString(x_dir, 20, f"Página {self._pageNumber} de {page_count}")
        self.restoreState()


class GeradorContratosApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("A.I.C // SISTEMA DE CONTRATOS E RELATÓRIOS - v5.2")
        self.geometry("1120x830")
        self.minsize(1000, 740)

        self.cor_fundo = "#0B0F19"
        self.cor_painel = "#131B2E"
        self.cor_destaque = "#00F0FF"
        self.cor_texto = "#E2E8F0"

        self.configure(fg_color=self.cor_fundo)
        self.aba_atual = "Contratos"
        self.modulo_atual = "Trabalhista"
        self.paginas_fotos = []

        self._construir_interface()
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)

    def _ao_fechar(self):
        if hasattr(self, "alvo_laranja"):
            self.alvo_laranja.parar()
        self.destroy()

    def _eh_modulo_pj(self):
        return self.modulo_atual == "Trabalhista"

    def _construir_interface(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # --- SIDEBAR ---
        self.sidebar = ctk.CTkFrame(self, width=255, corner_radius=0, fg_color=self.cor_painel)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        ctk.CTkLabel(
            self.sidebar, text="A.I.C",
            font=ctk.CTkFont(family="Consolas", size=34, weight="bold"),
            text_color=self.cor_destaque
        ).pack(pady=(22, 0))

        ctk.CTkLabel(
            self.sidebar, text="AGÊNCIA DE INVESTIGAÇÃO\nCHARLIE",
            font=ctk.CTkFont(size=11, weight="bold"), text_color="#94A3B8"
        ).pack(pady=(0, 15))

        ctk.CTkLabel(
            self.sidebar, text="AMBIENTE",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color="#94A3B8"
        ).pack(anchor="w", padx=20, pady=(4, 4))

        self.btn_nav_contratos = ctk.CTkButton(
            self.sidebar, text="CONTRATOS",
            height=36, corner_radius=6,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            command=lambda: self.alternar_aba("Contratos")
        )
        self.btn_nav_contratos.pack(fill="x", padx=15, pady=3)

        self.btn_nav_relatorios = ctk.CTkButton(
            self.sidebar, text="RELATÓRIOS",
            height=36, corner_radius=6,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            command=lambda: self.alternar_aba("Relatorios")
        )
        self.btn_nav_relatorios.pack(fill="x", padx=15, pady=(3, 12))

        ctk.CTkLabel(
            self.sidebar, text="MÓDULOS OPERACIONAIS",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=self.cor_destaque
        ).pack(anchor="w", padx=20, pady=(6, 8))

        self.botoes_menu = {}
        for modulo in MODULOS_OBJETO.keys():
            btn = ctk.CTkButton(
                self.sidebar,
                text=f"▸ {modulo.upper()}",
                anchor="w",
                height=38,
                corner_radius=6,
                font=ctk.CTkFont(size=12, weight="bold"),
                fg_color="transparent",
                text_color=self.cor_texto,
                hover_color="#1E293B",
                command=lambda m=modulo: self.selecionar_modulo(m)
            )
            btn.pack(fill="x", padx=15, pady=3)
            self.botoes_menu[modulo] = btn

        self.alvo_laranja = AlvoAnimadoLaranja(
            self.sidebar,
            size=76,
            bg_color=self.cor_painel
        )
        self.alvo_laranja.pack(pady=(12, 6))
        self.alvo_laranja.iniciar()

        info_box = ctk.CTkFrame(self.sidebar, fg_color="#0B0F19", corner_radius=8, border_width=1, border_color="#1E293B")
        info_box.pack(side="bottom", fill="x", padx=15, pady=15)
        ctk.CTkLabel(
            info_box,
            text=f"DETETIVE RESPONSÁVEL:\n{DADOS_CONTRATADO['responsavel']}\nIM: {DADOS_CONTRATADO['inscricao_municipal']}\n{DADOS_CONTRATADO['telefone']}",
            font=ctk.CTkFont(size=10), text_color="#94A3B8", justify="left"
        ).pack(padx=10, pady=8, anchor="w")

        # --- CONTAINER PRINCIPAL ---
        self.container_abas = ctk.CTkFrame(self, fg_color="transparent")
        self.container_abas.grid(row=0, column=1, sticky="nsew", padx=20, pady=15)
        self.container_abas.grid_rowconfigure(0, weight=1)
        self.container_abas.grid_columnconfigure(0, weight=1)

        self.aba_contratos = self._criar_aba_contratos()
        self.aba_relatorios = self._criar_aba_relatorios()

        self.aba_contratos.grid(row=0, column=0, sticky="nsew")
        self.aba_relatorios.grid(row=0, column=0, sticky="nsew")

        self.criar_nova_pagina_fotos()
        self.selecionar_modulo("Trabalhista")
        self.alternar_aba("Contratos")

    # =========================================================================
    # ABA 1: CONTRATOS
    # =========================================================================
    def _criar_aba_contratos(self):
        frame = ctk.CTkFrame(self.container_abas, fg_color="transparent")
        frame.grid_rowconfigure(1, weight=1)
        frame.grid_columnconfigure(0, weight=1)

        top_bar = ctk.CTkFrame(frame, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        top_bar.grid_columnconfigure(0, weight=1)

        self.lbl_titulo_contrato = ctk.CTkLabel(
            top_bar,
            text="CONTRATOS // MÓDULO TRABALHISTA",
            font=ctk.CTkFont(family="Consolas", size=20, weight="bold"),
            text_color=self.cor_destaque
        )
        self.lbl_titulo_contrato.grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            top_bar,
            text="RELATÓRIO ▸",
            width=145,
            height=34,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            fg_color="#1E293B",
            hover_color="#293548",
            border_width=1,
            border_color=self.cor_destaque,
            text_color=self.cor_destaque,
            command=lambda: self.alternar_aba("Relatorios")
        ).grid(row=0, column=1, sticky="e")

        self.scroll_contrato = ctk.CTkScrollableFrame(
            frame, fg_color=self.cor_painel, corner_radius=10,
            border_width=1, border_color="#1E293B"
        )
        self.scroll_contrato.grid(row=1, column=0, sticky="nsew", pady=(0, 12))
        self.scroll_contrato.grid_columnconfigure((0, 1, 2), weight=1)

        self.lbl_sec_contratante = self._criar_secao(self.scroll_contrato, "1. QUALIFICAÇÃO DO CONTRATANTE (EMPRESA / PJ)", 0)

        self.entry_nome = self._criar_campo(self.scroll_contrato, "Razão Social da Empresa *", 1, 0, colspan=2)
        self.entry_doc = self._criar_campo(self.scroll_contrato, "CNPJ *", 1, 2)

        self.entry_endereco = self._criar_campo(self.scroll_contrato, "Sede / Logradouro e Número (Rua/Av., nº)", 2, 0, colspan=2)
        self.entry_bairro = self._criar_campo(self.scroll_contrato, "Bairro", 2, 2)

        self.entry_cidade_uf = self._criar_campo(self.scroll_contrato, "Cidade / UF", 3, 0)
        self.entry_cidade_uf.insert(0, "Piracicaba/SP")
        self.entry_cep = self._criar_campo(self.scroll_contrato, "CEP", 3, 1)
        self.entry_ie = self._criar_campo(self.scroll_contrato, "Inscrição Estadual (se aplicável)", 3, 2)

        self.entry_telefone = self._criar_campo(self.scroll_contrato, "Telefone / WhatsApp", 4, 0)
        self.entry_email = self._criar_campo(self.scroll_contrato, "E-mail", 4, 1, colspan=2)

        self.frame_rep = ctk.CTkFrame(
            self.scroll_contrato, fg_color="#0E1525", corner_radius=8,
            border_width=1, border_color="#1E293B"
        )
        self.frame_rep.grid(row=5, column=0, columnspan=3, sticky="ew", padx=10, pady=(10, 4))
        self.frame_rep.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(
            self.frame_rep, text="REPRESENTANTE LEGAL DA EMPRESA",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=self.cor_destaque
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=10, pady=(8, 4))

        self.entry_rep_nome = self._criar_campo(self.frame_rep, "Nome Completo do Representante Legal *", 1, 0, colspan=2)
        self.entry_rep_cargo = self._criar_campo(self.frame_rep, "Cargo / Função (ex: Sócio-Administrador)", 1, 2)

        self.entry_rep_nac = self._criar_campo(self.frame_rep, "Nacionalidade (ex: brasileiro(a))", 2, 0)
        self.entry_rep_nac.insert(0, "brasileiro(a)")
        self.entry_rep_ec = self._criar_campo(self.frame_rep, "Estado Civil", 2, 1)
        self.entry_rep_prof = self._criar_campo(self.frame_rep, "Profissão", 2, 2)

        self.entry_rep_cpf = self._criar_campo(self.frame_rep, "CPF do Representante *", 3, 0)
        self.entry_rep_rg = self._criar_campo(self.frame_rep, "RG do Representante", 3, 1, colspan=2)

        self.frame_pf_extra = ctk.CTkFrame(self.scroll_contrato, fg_color="transparent")
        self.frame_pf_extra.grid(row=6, column=0, columnspan=3, sticky="ew")
        self.frame_pf_extra.grid_columnconfigure((0, 1, 2), weight=1)

        self.entry_pf_nac = self._criar_campo(self.frame_pf_extra, "Nacionalidade (ex: brasileiro(a))", 0, 0)
        self.entry_pf_nac.insert(0, "brasileiro(a)")
        self.entry_pf_ec = self._criar_campo(self.frame_pf_extra, "Estado Civil", 0, 1)
        self.entry_pf_prof = self._criar_campo(self.frame_pf_extra, "Profissão", 0, 2)
        self.entry_pf_rg = self._criar_campo(self.frame_pf_extra, "RG", 1, 0, colspan=3)

        self._criar_secao(self.scroll_contrato, "2. OBJETO, PRAZO, HONORÁRIOS E FORO", 7)

        self.entry_investigado = self._criar_campo(self.scroll_contrato, "Nome / Identificação do(a) Investigado(a) ou Bem *", 8, 0, colspan=3)

        self.entry_prazo_num = self._criar_campo(self.scroll_contrato, "Prazo (ex: 5 ou 5 (cinco))", 9, 0)
        self.combo_tipo_prazo = ctk.CTkOptionMenu(
            self.scroll_contrato, values=["dias úteis", "dias corridos"],
            height=34, fg_color="#0B0F19", button_color="#1E293B", text_color=self.cor_texto
        )
        self.combo_tipo_prazo.grid(row=9, column=1, sticky="ew", padx=10, pady=5)

        self.entry_valor = self._criar_campo(self.scroll_contrato, "Valor Total Líquido R$ (ex: 2200.00) *", 9, 2)

        self.entry_pix = self._criar_campo(
            self.scroll_contrato,
            f"Chave PIX para Pagamento (ex: {DADOS_CONTRATADO['pix_padrao']})",
            10, 0, colspan=2
        )
        self.entry_pix.insert(0, DADOS_CONTRATADO["pix_padrao"])

        self.entry_foro = self._criar_campo(self.scroll_contrato, "Comarca do Foro", 10, 2)
        self.entry_foro.insert(0, "Piracicaba - SP")

        ctk.CTkLabel(
            self.scroll_contrato, text="Descrição Específica dos Serviços (Cláusula 1ª - Editável):",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#94A3B8"
        ).grid(row=11, column=0, columnspan=3, sticky="w", padx=12, pady=(10, 2))

        self.txt_objeto = ctk.CTkTextbox(
            self.scroll_contrato, height=80, fg_color="#0B0F19",
            border_color="#334155", border_width=1, text_color=self.cor_texto
        )
        self.txt_objeto.grid(row=12, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 12))

        ctk.CTkButton(
            frame,
            text="[ SALVAR E GERAR CONTRATO EM PDF ]",
            height=46,
            font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
            fg_color=self.cor_destaque,
            text_color="#0B0F19",
            hover_color="#00C4D4",
            command=self.gerar_pdf_contrato
        ).grid(row=2, column=0, sticky="ew")

        return frame

    # =========================================================================
    # ABA 2: RELATÓRIOS (PADRÃO PERICIAL/JURÍDICO ABNT)
    # =========================================================================
    def _criar_aba_relatorios(self):
        frame = ctk.CTkFrame(self.container_abas, fg_color="transparent")
        frame.grid_rowconfigure(1, weight=1)
        frame.grid_columnconfigure(0, weight=1)

        top_bar = ctk.CTkFrame(frame, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        top_bar.grid_columnconfigure(0, weight=1)

        self.lbl_titulo_relatorio = ctk.CTkLabel(
            top_bar,
            text="RELATÓRIOS // MÓDULO TRABALHISTA",
            font=ctk.CTkFont(family="Consolas", size=20, weight="bold"),
            text_color=self.cor_destaque
        )
        self.lbl_titulo_relatorio.grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            top_bar,
            text="◂ CONTRATOS",
            width=145,
            height=34,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            fg_color="#1E293B",
            hover_color="#293548",
            border_width=1,
            border_color=self.cor_destaque,
            text_color=self.cor_destaque,
            command=lambda: self.alternar_aba("Contratos")
        ).grid(row=0, column=1, sticky="e")

        self.scroll_relatorio = ctk.CTkScrollableFrame(
            frame, fg_color=self.cor_painel, corner_radius=10,
            border_width=1, border_color="#1E293B"
        )
        self.scroll_relatorio.grid(row=1, column=0, sticky="nsew", pady=(0, 12))
        self.scroll_relatorio.grid_columnconfigure((0, 1, 2), weight=1)

        self._criar_secao(self.scroll_relatorio, "1. DADOS DO CONTRATANTE E IDENTIFICAÇÃO DO CASO", 0)

        self.entry_rel_cliente = self._criar_campo(self.scroll_relatorio, "Contratante / Razão Social *", 1, 0, colspan=2)
        self.entry_rel_doc = self._criar_campo(self.scroll_relatorio, "CNPJ / CPF", 1, 2)

        self.entry_rel_rep = self._criar_campo(self.scroll_relatorio, "Representante Legal (se Pessoa Jurídica)", 2, 0)
        self.entry_rel_alvo = self._criar_campo(self.scroll_relatorio, "Alvo / Investigado(a) / Objeto *", 2, 1)
        self.entry_rel_periodo = self._criar_campo(self.scroll_relatorio, "Período das Diligências (ex: 10/11 a 15/11/2026)", 2, 2)

        self._criar_secao(self.scroll_relatorio, "2. RELATO CRONOLÓGICO E FACTUAL DAS DILIGÊNCIAS (EDITÁVEL)", 3)

        self.txt_rel_resumo = ctk.CTkTextbox(
            self.scroll_relatorio, height=130, fg_color="#0B0F19",
            border_color="#334155", border_width=1, text_color=self.cor_texto
        )
        self.txt_rel_resumo.grid(row=4, column=0, columnspan=3, sticky="ew", padx=10, pady=(4, 10))

        self._criar_secao(self.scroll_relatorio, "3. PRANCHAS DE EVIDÊNCIAS FOTOGRÁFICAS (2 FOTOS DO MESMO TAMANHO POR FOLHA)", 5)

        self.frame_paginas_fotos = ctk.CTkFrame(self.scroll_relatorio, fg_color="transparent")
        self.frame_paginas_fotos.grid(row=6, column=0, columnspan=3, sticky="ew", padx=6, pady=(0, 10))
        self.frame_paginas_fotos.grid_columnconfigure(0, weight=1)

        bottom_bar = ctk.CTkFrame(frame, fg_color="transparent")
        bottom_bar.grid(row=2, column=0, sticky="ew")
        bottom_bar.grid_columnconfigure(0, weight=1)
        bottom_bar.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            bottom_bar,
            text="[ + CRIAR NOVA PÁGINA ]",
            height=46,
            font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
            fg_color="#1E293B",
            hover_color="#283548",
            border_width=1,
            border_color=self.cor_destaque,
            text_color=self.cor_destaque,
            command=self.criar_nova_pagina_fotos
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkButton(
            bottom_bar,
            text="[ SALVAR PDF ]",
            height=46,
            font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
            fg_color=self.cor_destaque,
            text_color="#0B0F19",
            hover_color="#00C4D4",
            command=self.gerar_pdf_relatorio
        ).grid(row=0, column=1, sticky="ew", padx=(8, 0))

        return frame

    def criar_nova_pagina_fotos(self):
        num_pag = len(self.paginas_fotos) + 1

        card_pag = ctk.CTkFrame(
            self.frame_paginas_fotos, fg_color="#0E1525", corner_radius=8,
            border_width=1, border_color="#1E293B"
        )
        card_pag.pack(fill="x", pady=6)
        card_pag.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            card_pag,
            text=f"FOLHA DE EVIDÊNCIAS #{num_pag} — 2 FOTOS (SUPERIOR / INFERIOR)",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=self.cor_destaque
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(8, 4))

        pagina_dados = {
            "card": card_pag,
            "slots": []
        }

        for idx_foto in (1, 2):
            slot_frame = ctk.CTkFrame(
                card_pag, fg_color="#131B2E", corner_radius=6,
                border_width=1, border_color="#23304A"
            )
            slot_frame.grid(row=idx_foto, column=0, sticky="ew", padx=12, pady=(4, 8 if idx_foto == 2 else 4))
            slot_frame.grid_columnconfigure(1, weight=1)

            ctk.CTkLabel(
                slot_frame,
                text=f"Foto {idx_foto}:",
                font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
                text_color=self.cor_texto
            ).grid(row=0, column=0, padx=(10, 6), pady=8, sticky="w")

            entry_path = ctk.CTkEntry(
                slot_frame,
                placeholder_text=f"Caminho da Foto {idx_foto} (JPG / PNG)...",
                height=32,
                fg_color="#0B0F19",
                border_color="#334155",
                text_color="#94A3B8"
            )
            entry_path.grid(row=0, column=1, padx=6, pady=8, sticky="ew")

            entry_data_hora = ctk.CTkEntry(
                slot_frame,
                placeholder_text="Data/Hora (opcional)",
                width=185,
                height=32,
                fg_color="#0B0F19",
                border_color="#334155",
                text_color=self.cor_texto
            )
            entry_data_hora.grid(row=0, column=2, padx=6, pady=8)

            btn_escolher = ctk.CTkButton(
                slot_frame,
                text="Selecionar Foto",
                width=125,
                height=32,
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color="#1E293B",
                hover_color="#2A3B52",
                text_color=self.cor_destaque,
                command=lambda ep=entry_path: self._selecionar_arquivo_foto(ep)
            )
            btn_escolher.grid(row=0, column=3, padx=(6, 10), pady=8)

            pagina_dados["slots"].append({
                "path": entry_path,
                "data_hora": entry_data_hora
            })

        self.paginas_fotos.append(pagina_dados)

    def _selecionar_arquivo_foto(self, entry_widget):
        caminho = filedialog.askopenfilename(
            title="Selecionar Fotografia de Evidência",
            filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Todos os arquivos", "*.*")]
        )
        if caminho:
            entry_widget.delete(0, "end")
            entry_widget.insert(0, caminho)

    # =========================================================================
    # NAVEGAÇÃO ENTRE ABAS E MÓDULOS
    # =========================================================================
    def alternar_aba(self, aba):
        self.aba_atual = aba
        if aba == "Contratos":
            self.aba_contratos.tkraise()
            self.btn_nav_contratos.configure(fg_color=self.cor_destaque, text_color="#0B0F19")
            self.btn_nav_relatorios.configure(fg_color="transparent", text_color=self.cor_texto)
        else:
            self.aba_relatorios.tkraise()
            self.btn_nav_relatorios.configure(fg_color=self.cor_destaque, text_color="#0B0F19")
            self.btn_nav_contratos.configure(fg_color="transparent", text_color=self.cor_texto)

    def selecionar_modulo(self, modulo):
        self.modulo_atual = modulo
        self.lbl_titulo_contrato.configure(text=f"CONTRATOS // MÓDULO {modulo.upper()}")
        self.lbl_titulo_relatorio.configure(text=f"RELATÓRIOS // MÓDULO {modulo.upper()}")

        for nome, btn in self.botoes_menu.items():
            if nome == modulo:
                btn.configure(fg_color="#1E293B", text_color=self.cor_destaque)
            else:
                btn.configure(fg_color="transparent", text_color=self.cor_texto)

        if self._eh_modulo_pj():
            self.lbl_sec_contratante.configure(text="1. QUALIFICAÇÃO DO CONTRATANTE (EMPRESA / PJ)")
            self.entry_nome.configure(placeholder_text="Razão Social da Empresa *")
            self.entry_doc.configure(placeholder_text="CNPJ *")
            self.entry_endereco.configure(placeholder_text="Sede / Logradouro e Número (Rua/Av., nº)")
            self.frame_rep.grid()
            self.frame_pf_extra.grid_remove()
        else:
            self.lbl_sec_contratante.configure(text="1. QUALIFICAÇÃO DO CONTRATANTE (EDITÁVEL)")
            self.entry_nome.configure(placeholder_text="Nome Completo / Razão Social *")
            self.entry_doc.configure(placeholder_text="CPF / CNPJ *")
            self.entry_endereco.configure(placeholder_text="Logradouro e Número (Rua/Av., nº)")
            self.frame_rep.grid_remove()
            self.frame_pf_extra.grid()

        self.txt_objeto.delete("1.0", "end")
        self.txt_objeto.insert("1.0", MODULOS_OBJETO[modulo])

        self.txt_rel_resumo.delete("1.0", "end")
        self.txt_rel_resumo.insert("1.0", MODULOS_RELATORIO[modulo])

    def _criar_secao(self, parent, titulo, row):
        lbl = ctk.CTkLabel(
            parent, text=titulo,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=self.cor_destaque
        )
        lbl.grid(row=row, column=0, columnspan=3, sticky="w", padx=12, pady=(12, 5))
        return lbl

    def _criar_campo(self, parent, placeholder, row, col, colspan=1):
        entry = ctk.CTkEntry(
            parent,
            placeholder_text=placeholder,
            height=34,
            fg_color="#0B0F19",
            border_color="#334155",
            text_color=self.cor_texto
        )
        entry.grid(row=row, column=col, columnspan=colspan, sticky="ew", padx=10, pady=5)
        return entry

    # =========================================================================
    # GERAÇÃO DE PDF - CONTRATO (2 PÁGINAS)
    # =========================================================================
    def gerar_pdf_contrato(self):
        eh_pj = self._eh_modulo_pj()
        tipo_prazo = self.combo_tipo_prazo.get()

        dados = {
            "eh_pj": eh_pj,
            "nome": self.entry_nome.get().strip(),
            "doc": self.entry_doc.get().strip(),
            "endereco": self.entry_endereco.get().strip() or "________________________________",
            "bairro": self.entry_bairro.get().strip() or "________________",
            "cidade_uf": self.entry_cidade_uf.get().strip() or "________________",
            "cep": self.entry_cep.get().strip() or "__________",
            "ie": self.entry_ie.get().strip(),
            "telefone": self.entry_telefone.get().strip() or "________________",
            "email": self.entry_email.get().strip() or "________________",
            "nacionalidade": self.entry_pf_nac.get().strip() or "________________",
            "estado_civil": self.entry_pf_ec.get().strip() or "________________",
            "profissao": self.entry_pf_prof.get().strip() or "________________",
            "rg": self.entry_pf_rg.get().strip() or "________________",
            "rep_nome": self.entry_rep_nome.get().strip() or "________________________________",
            "rep_cargo": self.entry_rep_cargo.get().strip() or "________________",
            "rep_nac": self.entry_rep_nac.get().strip() or "________________",
            "rep_ec": self.entry_rep_ec.get().strip() or "________________",
            "rep_prof": self.entry_rep_prof.get().strip() or "________________",
            "rep_cpf": self.entry_rep_cpf.get().strip() or "________________",
            "rep_rg": self.entry_rep_rg.get().strip() or "________________",
            "investigado": self.entry_investigado.get().strip() or "________________________________",
            "prazo_completo": _formatar_prazo(self.entry_prazo_num.get(), tipo_prazo),
            "pix": self.entry_pix.get().strip() or DADOS_CONTRATADO["pix_padrao"],
            "foro": self.entry_foro.get().strip() or "Piracicaba - SP",
            "objeto": self.txt_objeto.get("1.0", "end").strip()
        }

        valor_str = self.entry_valor.get().strip().replace(",", ".")

        if not dados["nome"] or not dados["doc"] or not valor_str:
            messagebox.showwarning(
                "Campos Obrigatórios",
                "Preencha pelo menos a Razão Social/Nome, CNPJ/CPF e o Valor Total."
            )
            return

        try:
            valor_total = float(valor_str)
            metade = valor_total / 2
            dados["valor_total"] = f"{valor_total:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            dados["valor_metade"] = f"{metade:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except ValueError:
            messagebox.showerror("Valor Inválido", "Digite um valor numérico válido para os honorários (ex: 2200.00).")
            return

        nome_limpo = "".join(c for c in dados["nome"].split()[0] if c.isalnum()) or "Cliente"
        arquivo_padrao = f"Contrato_AIC_{self.modulo_atual.replace(' ', '_')}_{nome_limpo}.pdf"

        caminho_pdf = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("Arquivos PDF", "*.pdf")],
            initialfile=arquivo_padrao,
            title="Salvar Contrato em PDF"
        )

        if not caminho_pdf:
            return

        try:
            self._construir_pdf_contrato(caminho_pdf, dados)
            messagebox.showinfo("Contrato Gerado", f"PDF salvo com sucesso em:\n{caminho_pdf}")
        except Exception as e:
            messagebox.showerror("Erro ao Gerar PDF", f"Falha na geração do arquivo:\n{str(e)}")

    def _construir_pdf_contrato(self, caminho, d):
        pdf = SimpleDocTemplate(
            caminho, pagesize=A4,
            rightMargin=36, leftMargin=36, topMargin=28, bottomMargin=38
        )
        styles = getSampleStyleSheet()

        st_agency = ParagraphStyle('Agency', parent=styles['Normal'], alignment=TA_CENTER, fontSize=10.5, leading=12.5, textColor=colors.HexColor("#0F172A"))
        st_contact = ParagraphStyle('Contact', parent=styles['Normal'], alignment=TA_CENTER, fontSize=7.8, leading=9.5, spaceAfter=5, textColor=colors.HexColor("#334155"))
        st_title = ParagraphStyle('Title', parent=styles['Heading1'], alignment=TA_CENTER, fontSize=10, leading=12, spaceAfter=2, textColor=colors.HexColor("#0F172A"))
        st_subtitle = ParagraphStyle('Subtitle', parent=styles['Normal'], alignment=TA_CENTER, fontSize=7.8, leading=10, spaceAfter=6, textColor=colors.HexColor("#475569"))
        st_sec = ParagraphStyle('Sec', parent=styles['Heading2'], fontSize=8.5, leading=10.5, spaceBefore=5, spaceAfter=2, textColor=colors.HexColor("#0F172A"))
        st_body = ParagraphStyle('Body', parent=styles['Normal'], alignment=TA_JUSTIFY, fontSize=8.1, leading=10.6, spaceAfter=3, textColor=colors.HexColor("#1E293B"))
        st_bullet = ParagraphStyle('Bullet', parent=st_body, leftIndent=10, spaceAfter=2)
        st_sign = ParagraphStyle('Sign', parent=styles['Normal'], alignment=TA_CENTER, fontSize=7.8, leading=10)
        st_wit = ParagraphStyle('Wit', parent=styles['Normal'], alignment=TA_LEFT, fontSize=7.8, leading=10.2)

        story = []

        nome_ag = DADOS_CONTRATADO["nome_fantasia"].strip()
        sigla_ag = DADOS_CONTRATADO["sigla"].strip()
        titulo_topo = nome_ag.upper() if nome_ag.upper().startswith(sigla_ag.upper()) else f"{sigla_ag.upper()} - {nome_ag.upper()}"

        story.append(Paragraph(f"<b>{titulo_topo}</b>", st_agency))
        story.append(Paragraph(f"{DADOS_CONTRATADO['telefone']} &nbsp;|&nbsp; {DADOS_CONTRATADO['email']}", st_contact))

        story.append(Paragraph("<b>CONTRATO DE PRESTAÇÃO DE SERVIÇOS DE INVESTIGAÇÃO PARTICULAR</b>", st_title))
        story.append(Paragraph(
            f"Instrumento Particular Regido pela Lei Federal nº 13.432/2017 e Código Civil Brasileiro &nbsp;|&nbsp; "
            f"<b>Módulo: {self.modulo_atual.upper()}</b>", st_subtitle
        ))

        story.append(Paragraph("<b>QUALIFICAÇÃO DAS PARTES CONTRATANTES</b>", st_sec))

        if d["eh_pj"]:
            ie_txt = f", Inscrição Estadual nº {d['ie']}" if d["ie"] else ""
            txt_contratante = (
                f"<b>CONTRATANTE:</b> <b>{d['nome']}</b>, pessoa jurídica de direito privado, inscrita no CNPJ sob o nº "
                f"<b>{d['doc']}</b>{ie_txt}, com sede na {d['endereco']}, Bairro {d['bairro']}, Cidade/UF {d['cidade_uf']}, "
                f"CEP {d['cep']}, telefone {d['telefone']}, e-mail {d['email']}, neste ato representada na forma de seu "
                f"ato constitutivo por seu(sua) representante legal <b>{d['rep_nome']}</b>, nacionalidade {d['rep_nac']}, "
                f"estado civil {d['rep_ec']}, profissão {d['rep_prof']}, cargo/função {d['rep_cargo']}, portador(a) do "
                f"RG nº {d['rep_rg']} e inscrito(a) no CPF sob o nº <b>{d['rep_cpf']}</b>."
            )
        else:
            txt_contratante = (
                f"<b>CONTRATANTE:</b> {d['nome']}, nacionalidade {d['nacionalidade']}, estado civil {d['estado_civil']}, "
                f"profissão {d['profissao']}, inscrito(a) no CPF/CNPJ sob o nº {d['doc']}, portador(a) do RG nº {d['rg']}, "
                f"residente e domiciliado(a) / com sede na {d['endereco']}, Bairro {d['bairro']}, Cidade/UF {d['cidade_uf']}, "
                f"CEP {d['cep']}, telefone {d['telefone']}, e-mail {d['email']}."
            )
        story.append(Paragraph(txt_contratante, st_body))

        txt_contratado = (
            f"<b>CONTRATADO:</b> {DADOS_CONTRATADO['responsavel']}, atuando sob o nome fantasia "
            f"<b>{DADOS_CONTRATADO['nome_fantasia']}</b>, detetive particular autônomo, inscrito no CPF sob o nº "
            f"{DADOS_CONTRATADO['cpf']} e regularmente cadastrado como prestador autônomo junto à Prefeitura Municipal "
            f"sob a Inscrição Municipal nº {DADOS_CONTRATADO['inscricao_municipal']}, telefone {DADOS_CONTRATADO['telefone']}, "
            f"e-mail {DADOS_CONTRATADO['email']}. As partes acima qualificadas têm entre si justo e acertado o presente "
            "Contrato de Prestação de Serviços de Investigação Particular, regido pelas cláusulas e condições seguintes:"
        )
        story.append(Paragraph(txt_contratado, st_body))

        story.append(Paragraph("<b>CLÁUSULA 1ª - DO OBJETO DA PRESTAÇÃO DE SERVIÇOS</b>", st_sec))
        story.append(Paragraph(
            f"O presente contrato tem por objeto a prestação de serviços técnicos de investigação particular e coleta lícita "
            f"de dados e informações pelo CONTRATADO em favor do CONTRATANTE, consistindo especificamente em: "
            f"<b>{d['objeto']}</b>, referente ao(à) investigado(a)/objeto: <b>{d['investigado']}</b>.",
            st_body
        ))
        story.append(Paragraph(
            "<b>Parágrafo Único:</b> A obrigação assumida pelo CONTRATADO é estritamente de meio, e não de resultado, "
            "comprometendo-se a empregar toda a diligência técnica, recursos operacionais e zelo profissional na busca "
            "dos fatos, sem garantir o desfecho específico desejado pelo CONTRATANTE.",
            st_body
        ))

        story.append(Paragraph("<b>CLÁUSULA 2ª - DO PRAZO DE EXECUÇÃO E ENTREGA</b>", st_sec))
        story.append(Paragraph(
            f"Os serviços ora contratados serão executados no prazo estimado de <b>{d['prazo_completo']}</b>, "
            "contados a partir da confirmação do pagamento da primeira parcela (sinal) e do fornecimento das informações "
            "iniciais indispensáveis pelo CONTRATANTE. <b>Parágrafo Único:</b> Ao término das diligências, o CONTRATADO "
            "entregará ao CONTRATANTE um Relatório Circunstanciado e Factual contendo o registro objetivo das apurações "
            "realizadas, acompanhado dos respectivos anexos (registros fotográficos, vídeos ou documentos obtidos "
            "licitamente), conforme o art. 9º da Lei nº 13.432/2017.",
            st_body
        ))

        story.append(Paragraph("<b>CLÁUSULA 3ª - DOS HONORÁRIOS, FORMA DE PAGAMENTO E NOTA FISCAL</b>", st_sec))
        story.append(Paragraph(
            f"Pelos serviços descritos na Cláusula 1ª, o CONTRATANTE pagará ao CONTRATADO o valor total líquido de "
            f"<b>R$ {d['valor_total']}</b>, a ser quitado da seguinte forma:",
            st_body
        ))
        story.append(Paragraph(
            f"• <b>Sinal (50%):</b> O valor de <b>R$ {d['valor_metade']}</b> no ato da assinatura deste instrumento, "
            "a título de início das operações e cobertura de custos mobilizados;",
            st_bullet
        ))
        story.append(Paragraph(
            f"• <b>Saldo Remanescente (50%):</b> O valor de <b>R$ {d['valor_metade']}</b> na data de conclusão dos trabalhos, "
            "previamente à entrega definitiva do Relatório Circunstanciado e das mídias coletadas.",
            st_bullet
        ))
        story.append(Paragraph(
            f"<b>Parágrafo Primeiro:</b> Os pagamentos deverão ser efetuados via transferência bancária ou PIX para a chave "
            f"<b>{d['pix']}</b>, servindo o comprovante bancário como recibo. <b>Parágrafo Segundo:</b> Como prestador "
            "autônomo regularmente inscrito no cadastro municipal, o CONTRATADO emitirá a respectiva Nota Fiscal de "
            "Serviços Eletrônica (NFS-e) referente aos honorários recebidos. Caso o CONTRATANTE seja Pessoa Jurídica "
            "sujeita a retenções tributárias na fonte (INSS, IRRF ou ISS), os respectivos encargos deverão ser acrescidos "
            "ou informados previamente para preservação do valor líquido ajustado. <b>Parágrafo Terceiro:</b> Eventuais "
            "despesas extraordinárias não previstas no escopo inicial (tais como viagens intermunicipais/interestaduais, "
            "pedágios de longa distância, hospedagens ou emissão de certidões cartorárias onerosas) somente serão "
            "realizadas mediante autorização prévia do CONTRATANTE e reembolsadas mediante apresentação de comprovantes.",
            st_body
        ))

        story.append(Paragraph("<b>CLÁUSULA 4ª - DA LEGALIDADE E LIMITES DA ATUAÇÃO</b>", st_sec))
        story.append(Paragraph(
            "O CONTRATADO atuará estritamente dentro dos limites estabelecidos pela Constituição Federal, pelo Código Penal "
            "e pela Lei nº 13.432/2017, sendo expressamente vedada a realização de quaisquer atos ilícitos, tais como "
            "interceptação telefônica ou telemática clandestina, invasão de domicílio, acesso não autorizado a sistemas "
            "informáticos privados, quebra de sigilo bancário ou fiscal sem ordem judicial, ou qualquer violação à intimidade "
            "que configure ilícito penal. <b>Parágrafo Único:</b> O CONTRATANTE declara expressamente possuir legítimo "
            "interesse jurídico, moral ou patrimonial na contratação da investigação, responsabilizando-se civil e "
            "criminalmente pela veracidade das informações fornecidas e pela destinação legal que vier a dar ao relatório "
            "e às provas entregues pelo CONTRATADO.",
            st_body
        ))

        story.append(Paragraph("<b>CLÁUSULA 5ª - DO SIGILO ABSOLUTO E PROTEÇÃO DE DADOS (LGPD)</b>", st_sec))
        story.append(Paragraph(
            "As partes obrigam-se a manter o mais absoluto sigilo e confidencialidade sobre a existência deste contrato, "
            "a identidade dos envolvidos, os métodos empregados e todo o conteúdo apurado durante a investigação, nos termos "
            "do art. 10, inciso I, da Lei nº 13.432/2017 e da Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018 - LGPD). "
            "<b>Parágrafo Único:</b> O dever de sigilo subsistirá mesmo após o encerramento ou rescisão deste instrumento "
            "por prazo indeterminado, respondendo a parte infratora por perdas e danos decorrentes de eventual vazamento "
            "ou divulgação não autorizada, ressalvadas as hipóteses de requisição judicial ou exercício regular de direito "
            "em processo judicial ou administrativo.",
            st_body
        ))

        story.append(Paragraph("<b>CLÁUSULA 6ª - DA RESCISÃO CONTRATUAL</b>", st_sec))
        story.append(Paragraph(
            "O presente contrato poderá ser rescindido por qualquer das partes mediante comunicação formal por escrito "
            "(inclusive por e-mail ou aplicativo de mensagens registrado neste contrato):",
            st_body
        ))
        story.append(Paragraph(
            "• <b>Por desistência do CONTRATANTE:</b> Caso o CONTRATANTE desista da investigação após o início dos trabalhos, "
            "o valor pago a título de sinal (50%) não será restituído, destinando-se à remuneração das horas técnicas já "
            "empregadas, planejamento operacional e mobilização;",
            st_bullet
        ))
        story.append(Paragraph(
            "• <b>Por impossibilidade superveniente ou caso fortuito:</b> Caso a execução se torne inviável por fato alheio "
            "à vontade das partes, o CONTRATADO prestará contas das diligências até então realizadas e entregará relatório "
            "parcial correspondente ao período trabalhado.",
            st_bullet
        ))

        story.append(Paragraph("<b>CLÁUSULA 7ª - DO FORO</b>", st_sec))
        story.append(Paragraph(
            f"Para dirimir quaisquer controvérsias oriundas deste contrato, as partes elegem o Foro da Comarca de "
            f"<b>{d['foro']}</b>, com renúncia expressa a qualquer outro, por mais privilegiado que seja. E, por estarem "
            "assim justas e contratadas, as partes assinam o presente instrumento em 02 (duas) vias de igual teor e forma, "
            "na presença das testemunhas abaixo.",
            st_body
        ))

        hoje = datetime.now()
        cidade_data = d['cidade_uf'].split('/')[0] if '/' in d['cidade_uf'] else "Piracicaba"
        data_formatada = f"{cidade_data}, {hoje.day:02d} de {MESES_PT[hoje.month]} de {hoje.year}."
        story.append(Spacer(1, 5))
        story.append(Paragraph(data_formatada, ParagraphStyle('Data', parent=st_body, alignment=TA_CENTER)))
        story.append(Spacer(1, 14))

        if d["eh_pj"]:
            assinatura_contratante = Paragraph(
                f"_________________________________________<br/>"
                f"<b>CONTRATANTE - {d['nome']}</b><br/>"
                f"CNPJ: {d['doc']}<br/>"
                f"Rep. Legal: {d['rep_nome']} (CPF: {d['rep_cpf']})",
                st_sign
            )
        else:
            assinatura_contratante = Paragraph(
                f"_________________________________________<br/>"
                f"<b>CONTRATANTE</b><br/>"
                f"{d['nome']}<br/>"
                f"CPF/CNPJ: {d['doc']}",
                st_sign
            )

        assinatura_detetive = Paragraph(
            f"_________________________________________<br/>"
            f"<b>CONTRATADO - DETETIVE PARTICULAR</b><br/>"
            f"{DADOS_CONTRATADO['responsavel']} | CPF: {DADOS_CONTRATADO['cpf']}<br/>"
            f"{DADOS_CONTRATADO['nome_fantasia']} (IM: {DADOS_CONTRATADO['inscricao_municipal']})",
            st_sign
        )

        tabela_partes = Table([[assinatura_contratante, assinatura_detetive]], colWidths=[260, 260])
        tabela_partes.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ]))
        story.append(tabela_partes)
        story.append(Spacer(1, 12))

        testemunha_1 = Paragraph(
            "<b>Testemunha 1:</b><br/>"
            "Assinatura: _______________________________<br/>"
            "Nome: ___________________________________<br/>"
            "CPF: _____________________________________",
            st_wit
        )
        testemunha_2 = Paragraph(
            "<b>Testemunha 2:</b><br/>"
            "Assinatura: _______________________________<br/>"
            "Nome: ___________________________________<br/>"
            "CPF: _____________________________________",
            st_wit
        )

        tabela_testemunhas = Table([[testemunha_1, testemunha_2]], colWidths=[260, 260])
        tabela_testemunhas.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 20),
        ]))
        story.append(tabela_testemunhas)

        pdf.build(
            story,
            canvasmaker=lambda *args, **kwargs: NumeredCanvas(
                *args, agencia_info=DADOS_CONTRATADO, tipo_doc="CONTRATO",
                incluir_cabecalho_todas=False, left_margin=36, right_margin=36, **kwargs
            )
        )

    # =========================================================================
    # GERAÇÃO DE PDF - RELATÓRIO PERICIAL/JURÍDICO (ABNT NBR 14724 / NBR 6024)
    # =========================================================================
    def gerar_pdf_relatorio(self):
        cliente = self.entry_rel_cliente.get().strip()
        alvo = self.entry_rel_alvo.get().strip()

        if not cliente or not alvo:
            messagebox.showwarning(
                "Campos Obrigatórios",
                "Preencha pelo menos o Contratante e o Alvo / Investigado(a)."
            )
            return

        paginas_coletadas = []
        for pag in self.paginas_fotos:
            slots_pag = []
            for s in pag["slots"]:
                slots_pag.append({
                    "path": s["path"].get().strip(),
                    "data_hora": s["data_hora"].get().strip()
                })
            paginas_coletadas.append(slots_pag)

        dados_rel = {
            "cliente": cliente,
            "doc": self.entry_rel_doc.get().strip() or "Não informado",
            "rep": self.entry_rel_rep.get().strip(),
            "alvo": alvo,
            "periodo": self.entry_rel_periodo.get().strip() or "Conforme diligências realizadas",
            "resumo": self.txt_rel_resumo.get("1.0", "end").strip(),
            "paginas_fotos": paginas_coletadas
        }

        nome_limpo = "".join(c for c in cliente.split()[0] if c.isalnum()) or "Caso"
        arquivo_padrao = f"Relatorio_Tecnico_AIC_{self.modulo_atual.replace(' ', '_')}_{nome_limpo}.pdf"

        caminho_pdf = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("Arquivos PDF", "*.pdf")],
            initialfile=arquivo_padrao,
            title="Salvar Relatório Técnico ABNT em PDF"
        )

        if not caminho_pdf:
            return

        try:
            self._construir_pdf_relatorio_abnt(caminho_pdf, dados_rel)
            messagebox.showinfo("Relatório Gerado", f"Relatório Técnico ABNT salvo com sucesso em:\n{caminho_pdf}")
        except Exception as e:
            messagebox.showerror("Erro ao Gerar PDF", f"Falha na geração do relatório:\n{str(e)}")

    def _preparar_imagem_proporcional(self, caminho_img, quadro_w, quadro_h):
        """Corrige orientação EXIF (evita foto virada) e encaixa num quadro de tamanho fixo."""
        if not caminho_img or not os.path.exists(caminho_img):
            return None

        with PILImage.open(caminho_img) as img_raw:
            img_corrigida = ImageOps.exif_transpose(img_raw)

            if img_corrigida.mode in ("RGBA", "P", "LA"):
                fundo_alpha = PILImage.new("RGB", img_corrigida.size, (255, 255, 255))
                if img_corrigida.mode == "P":
                    img_corrigida = img_corrigida.convert("RGBA")
                alpha = img_corrigida.split()[-1] if img_corrigida.mode in ("RGBA", "LA") else None
                fundo_alpha.paste(img_corrigida.convert("RGB"), mask=alpha)
                img_rgb = fundo_alpha
            else:
                img_rgb = img_corrigida.convert("RGB")

            orig_w, orig_h = img_rgb.size
            if orig_w <= 0 or orig_h <= 0:
                return None

            escala = min(quadro_w / float(orig_w), quadro_h / float(orig_h))
            nova_w = max(1, int(round(orig_w * escala)))
            nova_h = max(1, int(round(orig_h * escala)))

            img_redimensionada = img_rgb.resize((nova_w, nova_h), PILImage.Resampling.LANCZOS)

            quadro_final = PILImage.new("RGB", (int(quadro_w), int(quadro_h)), (255, 255, 255))
            pos_x = int((quadro_w - nova_w) / 2)
            pos_y = int((quadro_h - nova_h) / 2)
            quadro_final.paste(img_redimensionada, (pos_x, pos_y))

            temp_path = caminho_img + "_aic_temp_pdf.jpg"
            quadro_final.save(temp_path, format="JPEG", quality=92)
            return Image(temp_path, width=quadro_w, height=quadro_h), temp_path

    def _construir_pdf_relatorio_abnt(self, caminho, r):
        margem_esq = 85
        margem_dir = 57
        margem_sup = 64
        margem_inf = 46
        largura_util = A4[0] - margem_esq - margem_dir

        hoje = datetime.now()
        sigla_mod = self.modulo_atual[:4].upper().replace(" ", "")
        protocolo_doc = f"AIC-{hoje.strftime('%Y%m%d')}-{sigla_mod}"

        pdf = SimpleDocTemplate(
            caminho, pagesize=A4,
            rightMargin=margem_dir, leftMargin=margem_esq,
            topMargin=margem_sup, bottomMargin=margem_inf
        )
        styles = getSampleStyleSheet()

        st_titulo_doc = ParagraphStyle(
            'ABNTTituloDoc', parent=styles['Normal'], alignment=TA_CENTER,
            fontName='Helvetica-Bold', fontSize=11.5, leading=16, spaceAfter=3,
            textColor=colors.HexColor("#0F172A")
        )
        st_sub_doc = ParagraphStyle(
            'ABNTSubDoc', parent=styles['Normal'], alignment=TA_CENTER,
            fontName='Helvetica', fontSize=8.8, leading=13, spaceAfter=12,
            textColor=colors.HexColor("#475569")
        )
        st_secao = ParagraphStyle(
            'ABNTSecao', parent=styles['Normal'], alignment=TA_LEFT,
            fontName='Helvetica-Bold', fontSize=10, leading=14,
            spaceBefore=12, spaceAfter=6, textColor=colors.HexColor("#0F172A")
        )
        st_corpo = ParagraphStyle(
            'ABNTCorpo', parent=styles['Normal'], alignment=TA_JUSTIFY,
            fontName='Helvetica', fontSize=10, leading=15, firstLineIndent=28,
            spaceAfter=7, textColor=colors.HexColor("#1E293B")
        )
        st_tabela_label = ParagraphStyle(
            'ABNTTabLabel', parent=styles['Normal'], alignment=TA_LEFT,
            fontName='Helvetica-Bold', fontSize=8.8, leading=12,
            textColor=colors.HexColor("#0F172A")
        )
        st_tabela_val = ParagraphStyle(
            'ABNTTabVal', parent=styles['Normal'], alignment=TA_LEFT,
            fontName='Helvetica', fontSize=8.8, leading=12,
            textColor=colors.HexColor("#1E293B")
        )
        st_ident_foto = ParagraphStyle(
            'ABNTIdentFoto', parent=styles['Normal'], alignment=TA_LEFT,
            fontName='Helvetica-Bold', fontSize=8.5, leading=12,
            textColor=colors.HexColor("#FFFFFF")
        )
        st_assinatura = ParagraphStyle(
            'ABNTAssinatura', parent=styles['Normal'], alignment=TA_CENTER,
            fontName='Helvetica', fontSize=9.5, leading=14,
            textColor=colors.HexColor("#0F172A")
        )

        story = []
        arquivos_temporarios = []

        paginas_com_fotos = []
        for slots in r["paginas_fotos"]:
            fotos_validas = [s for s in slots if s["path"] and os.path.exists(s["path"])]
            if fotos_validas:
                paginas_com_fotos.append(slots)

        total_fotos = sum(
            1 for slots in paginas_com_fotos for s in slots if s["path"] and os.path.exists(s["path"])
        )
        total_pags_fotos = len(paginas_com_fotos)

        if total_pags_fotos == 0:
            faixa_paginas_txt = "Sem anexo fotográfico"
        elif total_pags_fotos == 1:
            faixa_paginas_txt = "Página 2 (folha única de evidências)"
        else:
            faixa_paginas_txt = f"Da página 2 até a página {1 + total_pags_fotos}"

        story.append(Paragraph("RELATÓRIO CIRCUNSTANCIADO DE INVESTIGAÇÃO PARTICULAR", st_titulo_doc))
        story.append(Paragraph(
            f"Instrumento Técnico Informativo nos termos do art. 9º da Lei Federal nº 13.432/2017 • Normas ABNT NBR 14724 / NBR 6024<br/>"
            f"<b>Natureza da Diligência:</b> {self.modulo_atual.upper()} | <b>Protocolo Interno:</b> {protocolo_doc}",
            st_sub_doc
        ))

        story.append(Paragraph("1 FICHA TÉCNICA E QUALIFICAÇÃO DA DEMANDA", st_secao))

        linhas_ficha = [
            [Paragraph("CONTRATANTE:", st_tabela_label), Paragraph(f"{r['cliente']} (CPF/CNPJ: {r['doc']})", st_tabela_val)],
        ]
        if r["rep"]:
            linhas_ficha.append([Paragraph("REPRESENTANTE LEGAL:", st_tabela_label), Paragraph(r["rep"], st_tabela_val)])
        linhas_ficha.extend([
            [Paragraph("ALVO / OBJETO:", st_tabela_label), Paragraph(r["alvo"], st_tabela_val)],
            [Paragraph("PERÍODO APURADO:", st_tabela_label), Paragraph(r["periodo"], st_tabela_val)],
            [
                Paragraph("DETETIVE RESPONSÁVEL:", st_tabela_label),
                Paragraph(
                    f"{DADOS_CONTRATADO['responsavel']} — CPF: {DADOS_CONTRATADO['cpf']} | "
                    f"Inscrição Municipal: {DADOS_CONTRATADO['inscricao_municipal']}",
                    st_tabela_val
                )
            ],
        ])

        tabela_ficha = Table(linhas_ficha, colWidths=[135, largura_util - 135])
        tabela_ficha.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor("#94A3B8")),
            ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(tabela_ficha)

        story.append(Paragraph("2 INVENTÁRIO E DISTRIBUIÇÃO DAS EVIDÊNCIAS FOTOGRÁFICAS", st_secao))

        dados_inventario = [
            [
                Paragraph("TOTAL DE FOTOS ANEXADAS", st_tabela_label),
                Paragraph("FOLHAS DE EVIDÊNCIAS", st_tabela_label),
                Paragraph("DISTRIBUIÇÃO NAS PÁGINAS", st_tabela_label),
            ],
            [
                Paragraph(f"{total_fotos} registro(s) fotográfico(s)", st_tabela_val),
                Paragraph(f"{total_pags_fotos} página(s) (até 2 por folha)", st_tabela_val),
                Paragraph(faixa_paginas_txt, st_tabela_val),
            ]
        ]
        tabela_inv = Table(dados_inventario, colWidths=[largura_util * 0.31, largura_util * 0.31, largura_util * 0.38])
        tabela_inv.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor("#94A3B8")),
            ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(tabela_inv)

        story.append(Paragraph("3 RELATO CIRCUNSTANCIADO E FACTUAL DOS FATOS APURADOS", st_secao))
        for paragrafo in r["resumo"].split("\n"):
            if paragrafo.strip():
                story.append(Paragraph(paragrafo.strip(), st_corpo))

        story.append(Paragraph("4 METODOLOGIA, LICITUDE E CADEIA DE CUSTÓDIA", st_secao))
        story.append(Paragraph(
            "As diligências consignadas neste instrumento foram conduzidas exclusivamente em vias públicas, "
            "estabelecimentos comerciais abertos ao público ou fontes abertas de acesso irrestrito, em estrita "
            "observância aos direitos e garantias fundamentais previstos na Constituição Federal, na Lei nº 13.432/2017 "
            "e na Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018).",
            st_corpo
        ))
        story.append(Paragraph(
            "Os registros fotográficos integrantes das pranchas anexas não sofreram qualquer edição, montagem ou "
            "adulteração de conteúdo, preservando-se os arquivos digitais matrizes sob guarda técnica para eventual "
            "exibição ou perícia judicial, caso requisitado pela autoridade competente.",
            st_corpo
        ))

        quadro_w = int(largura_util - 16)
        quadro_h = 225

        for idx_pag, slots in enumerate(paginas_com_fotos, start=1):
            num_pag_pdf = idx_pag + 1
            story.append(PageBreak())
            story.append(Paragraph(
                f"5 PRANCHA DE EVIDÊNCIAS FOTOGRÁFICAS — FOLHA {idx_pag} (PÁGINA {num_pag_pdf})",
                st_secao
            ))

            for idx_slot, s in enumerate(slots, start=1):
                if not s["path"] or not os.path.exists(s["path"]):
                    continue

                data_hora_txt = f" | DATA/HORA: {s['data_hora']}" if s["data_hora"] else ""
                cab_foto = f"REGISTRO FOTOGRÁFICO {idx_pag}.{idx_slot}{data_hora_txt}"

                prep = self._preparar_imagem_proporcional(s["path"], quadro_w, quadro_h)
                if prep:
                    img_flowable, temp_file = prep
                    arquivos_temporarios.append(temp_file)
                    celulas_slot = [
                        [Paragraph(cab_foto, st_ident_foto)],
                        [img_flowable]
                    ]
                else:
                    celulas_slot = [
                        [Paragraph(cab_foto, st_ident_foto)],
                        [Spacer(1, quadro_h)]
                    ]

                bloco_foto = Table(celulas_slot, colWidths=[largura_util])
                bloco_foto.setStyle(TableStyle([
                    ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor("#0F172A")),
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                    ('ALIGN', (0, 1), (0, 1), 'CENTER'),
                    ('VALIGN', (0, 1), (0, 1), 'MIDDLE'),
                    ('TOPPADDING', (0, 0), (-1, 0), 3),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 3),
                    ('TOPPADDING', (0, 1), (-1, 1), 3),
                    ('BOTTOMPADDING', (0, 1), (-1, 1), 3),
                    ('LEFTPADDING', (0, 0), (-1, -1), 6),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ]))
                story.append(bloco_foto)
                if idx_slot == 1:
                    story.append(Spacer(1, 6))

        story.append(Spacer(1, 14))
        story.append(Paragraph(
            "Nada mais havendo a consignar, encerra-se o presente Relatório Circunstanciado, devidamente assinado pelo "
            "profissional responsável para que produza seus efeitos legais e probatórios.",
            st_corpo
        ))
        story.append(Spacer(1, 10))
        data_extenso = f"Piracicaba - SP, {hoje.day:02d} de {MESES_PT[hoje.month]} de {hoje.year}."
        story.append(Paragraph(data_extenso, ParagraphStyle('ABNTData', parent=st_assinatura, alignment=TA_CENTER)))
        story.append(Spacer(1, 20))

        assinatura_detetive = Paragraph(
            "_______________________________________________________<br/>"
            f"<b>{DADOS_CONTRATADO['responsavel']}</b><br/>"
            "Detetive Particular Responsável • Lei nº 13.432/2017<br/>"
            f"{DADOS_CONTRATADO['nome_fantasia']} | CPF: {DADOS_CONTRATADO['cpf']} | IM: {DADOS_CONTRATADO['inscricao_municipal']}",
            st_assinatura
        )
        story.append(assinatura_detetive)

        try:
            pdf.build(
                story,
                canvasmaker=lambda *args, **kwargs: NumeredCanvas(
                    *args, agencia_info=DADOS_CONTRATADO, tipo_doc="RELATÓRIO",
                    protocolo=protocolo_doc, incluir_cabecalho_todas=True,
                    left_margin=margem_esq, right_margin=margem_dir, **kwargs
                )
            )
        finally:
            for temp_file in arquivos_temporarios:
                if os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except OSError:
                        pass


if __name__ == "__main__":
    login = TelaLogin()
    login.mainloop()

    if login.autenticado:
        app = GeradorContratosApp()
        app.mainloop()