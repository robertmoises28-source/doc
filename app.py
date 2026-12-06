import io
import json
import os
import re
import secrets
from datetime import datetime
from flask import Flask, request, send_file, render_template_string, redirect, url_for
from PIL import Image as PILImage, ImageOps
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

app = Flask(__name__)

PASTA_BASE = os.path.dirname(os.path.abspath(__file__))
PASTA_DADOS = os.path.join(PASTA_BASE, "data")
ARQUIVO_FILA = os.path.join(PASTA_DADOS, "fila_clientes.json")
CAMINHO_LOGO = os.path.join(PASTA_BASE, "logo-aic.jpg")

MODULOS = [
    "Trabalhista",
    "Conjugal",
    "Paradeiro de Pessoas e Bens",
    "Antecedentes Criminais",
    "Investigação Social",
]

CODIGOS_MODULO = {
    "Trabalhista": "TRAB",
    "Conjugal": "CONJ",
    "Paradeiro de Pessoas e Bens": "PARA",
    "Antecedentes Criminais": "ANTE",
    "Investigação Social": "INVS",
}

DESCRICAO_MODULO_CONTRATO = {
    "Trabalhista": (
        "diligências técnicas de investigação privada em âmbito trabalhista, incluindo "
        "acompanhamento de campo (campana), verificação de atividades laborais paralelas, "
        "constatação de concorrência desleal, desvio de conduta ou comprovação de aptidão física"
    ),
    "Conjugal": (
        "diligências técnicas de investigação privada em âmbito conjugal e familiar, incluindo "
        "acompanhamento de campo (campana) e registro objetivo de fatos e condutas em locais públicos"
    ),
    "Paradeiro de Pessoas e Bens": (
        "diligências técnicas de localização e apuração de paradeiro de pessoas ou bens, "
        "mediante consulta a fontes lícitas e observação de campo"
    ),
    "Antecedentes Criminais": (
        "levantamento e consolidação de informações públicas e registros lícitos pertinentes "
        "ao escopo solicitado pelo CONTRATANTE"
    ),
    "Investigação Social": (
        "diligências técnicas de investigação social e verificação factual de idoneidade, "
        "rotina e vínculos por meios lícitos"
    ),
}

TEXTO_PADRAO_RELATO = (
    "No período indicado na ficha técnica, foram executadas diligências externas de "
    "observação sistemática e registro factual em vias públicas e locais de acesso "
    "público, com o objetivo de verificar as atividades desempenhadas pelo(a) "
    "investigado(a), consignando objetivamente horários, deslocamentos e condutas "
    "observadas, sem juízo de valor ou inferência subjetiva."
)

TEXTO_METODOLOGIA_PADRAO = (
    "As diligências consignadas neste instrumento foram conduzidas exclusivamente em vias "
    "públicas, estabelecimentos comerciais abertos ao público ou fontes abertas de acesso "
    "irrestrito, em estrita observância aos direitos e garantias fundamentais previstos "
    "na Constituição Federal, na Lei nº 13.432/2017 e na Lei Geral de Proteção de "
    "Dados Pessoais (Lei nº 13.709/2018).\n"
    "Os registros fotográficos integrantes das pranchas anexas não sofreram qualquer "
    "edição, montagem ou adulteração de conteúdo, preservando-se os arquivos digitais "
    "matrizes sob guarda técnica para eventual exibição ou perícia judicial, caso "
    "requisitado pela autoridade competente."
)


def carregar_logo_pdf(max_largura: float = 52.0, max_altura: float = 34.0) -> tuple[ImageReader, float, float] | None:
    if not os.path.exists(CAMINHO_LOGO):
        return None
    try:
        with PILImage.open(CAMINHO_LOGO) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                img_pronta = img.convert("RGBA")
                formato = "PNG"
            else:
                img_pronta = img.convert("RGB")
                formato = "JPEG"

            larg_px, alt_px = img_pronta.size
            if larg_px <= 0 or alt_px <= 0:
                return None

            escala = min(max_largura / float(larg_px), max_altura / float(alt_px))
            draw_w = larg_px * escala
            draw_h = alt_px * escala

            buf = io.BytesIO()
            img_pronta.save(buf, format=formato, optimize=True)
            buf.seek(0)
            return ImageReader(buf), draw_w, draw_h
    except Exception:
        return None


def desenhar_banner_cabecalho(
    c: canvas.Canvas,
    x: float,
    y_topo: float,
    largura_banner: float,
    altura_banner: float,
    titulo: str,
    subtitulo: str,
    cor_fundo,
    cor_borda,
    logo_info: tuple[ImageReader, float, float] | None = None,
    texto_direita: str | None = None,
) -> float:
    y_base = y_topo - altura_banner

    c.setFillColor(cor_fundo)
    c.setStrokeColor(cor_borda)
    c.setLineWidth(1.0)
    c.rect(x, y_base, largura_banner, altura_banner, stroke=1, fill=1)

    x_conteudo = x + 10.0
    largura_logo_reservada = 0.0

    if logo_info:
        reader_logo, lw, lh = logo_info
        pad_v = max(2.0, (altura_banner - lh) / 2.0)
        y_logo = y_base + pad_v
        c.drawImage(reader_logo, x + 8.0, y_logo, width=lw, height=lh, mask="auto")
        largura_logo_reservada = lw + 10.0
        x_conteudo = x + 8.0 + largura_logo_reservada

    w_dir_reservada = 0.0
    if texto_direita:
        c.setFont("Helvetica-Bold", 8.0)
        w_box = c.stringWidth(texto_direita, "Helvetica-Bold", 8.0) + 14.0
        h_box = 16.0
        x_box = x + largura_banner - w_box - 8.0
        y_box = y_base + (altura_banner - h_box) / 2.0

        c.setFillColor(colors.HexColor("#1e293b"))
        c.setStrokeColor(colors.HexColor("#38bdf8"))
        c.setLineWidth(0.7)
        c.roundRect(x_box, y_box, w_box, h_box, 3, stroke=1, fill=1)

        c.setFillColor(colors.white)
        c.drawString(x_box + 7.0, y_box + 5.0, texto_direita)
        w_dir_reservada = w_box + 14.0

    largura_texto = max(60.0, largura_banner - (x_conteudo - x) - w_dir_reservada - 8.0)
    centro_texto_x = x_conteudo + largura_texto / 2.0

    c.setFillColor(colors.white)
    if subtitulo:
        c.setFont("Helvetica-Bold", 10.5)
        c.drawCentredString(centro_texto_x, y_base + altura_banner * 0.58, titulo)
        c.setFillColor(colors.HexColor("#e2e8f0"))
        c.setFont("Helvetica", 8.0)
        c.drawCentredString(centro_texto_x, y_base + altura_banner * 0.24, subtitulo)
    else:
        c.setFont("Helvetica-Bold", 11.0)
        c.drawCentredString(centro_texto_x, y_base + altura_banner * 0.38, titulo)

    c.setFillColor(colors.black)
    return y_base


def carregar_estado_fila() -> dict:
    padrao = {"links": {}, "envios": []}
    try:
        os.makedirs(PASTA_DADOS, exist_ok=True)
        if os.path.exists(ARQUIVO_FILA):
            with open(ARQUIVO_FILA, "r", encoding="utf-8") as arq:
                dados = json.load(arq)
                if isinstance(dados, dict):
                    dados.setdefault("links", {})
                    dados.setdefault("envios", [])
                    return dados
    except Exception:
        pass
    return padrao


def salvar_estado_fila(estado: dict) -> None:
    try:
        os.makedirs(PASTA_DADOS, exist_ok=True)
        with open(ARQUIVO_FILA, "w", encoding="utf-8") as arq:
            json.dump(estado, arq, ensure_ascii=False, indent=2)
    except Exception:
        pass


def criar_link_formulario(modulo: str) -> str:
    estado = carregar_estado_fila()
    token = secrets.token_urlsafe(8)
    estado["links"][token] = {
        "modulo": modulo if modulo in MODULOS else "Trabalhista",
        "criado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "usado": False,
    }
    salvar_estado_fila(estado)
    return token


def contar_pendentes_fila() -> int:
    estado = carregar_estado_fila()
    return sum(1 for item in estado.get("envios", []) if item.get("status") != "aplicado")


HTML_BASE = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>A.I.C // Sistema de Contratos e Relatórios</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Arial, sans-serif;
      background: #070d19;
      color: #e2e8f0;
    }
    .layout {
      display: flex;
      min-height: 100vh;
    }
    .sidebar {
      width: 250px;
      background: #0b1324;
      border-right: 1px solid #1e293b;
      padding: 18px 14px;
      flex-shrink: 0;
    }
    .brand {
      text-align: center;
      border-bottom: 1px solid #1e293b;
      padding-bottom: 14px;
      margin-bottom: 16px;
    }
    .brand-sigla {
      font-size: 26px;
      font-weight: bold;
      color: #38bdf8;
      letter-spacing: 2px;
    }
    .brand-sub {
      font-size: 11px;
      color: #94a3b8;
      margin-top: 4px;
    }
    .menu-label {
      font-size: 11px;
      text-transform: uppercase;
      color: #64748b;
      margin: 14px 0 8px 4px;
      font-weight: bold;
    }
    .nav-btn {
      display: block;
      width: 100%;
      text-align: left;
      padding: 10px 12px;
      margin-bottom: 8px;
      border-radius: 6px;
      text-decoration: none;
      color: #cbd5e1;
      background: #111c33;
      border: 1px solid #1e293b;
      font-size: 14px;
      font-weight: bold;
    }
    .nav-btn.ativo {
      background: #0284c7;
      color: #ffffff;
      border-color: #38bdf8;
    }
    .mod-item {
      padding: 7px 10px;
      margin-bottom: 5px;
      border-radius: 5px;
      font-size: 13px;
      color: #94a3b8;
      background: #0e172a;
      border: 1px solid #17233b;
    }
    .mod-item.ativo {
      color: #e0f2fe;
      border-color: #0284c7;
      background: #0c2742;
    }
    .main {
      flex: 1;
      padding: 20px;
      max-width: 980px;
    }
    .topbar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      background: #0e192d;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 12px 16px;
      margin-bottom: 18px;
    }
    .topbar-title {
      font-size: 15px;
      font-weight: bold;
      color: #38bdf8;
    }
    .topbar-actions {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      align-items: center;
    }
    .card {
      background: #0e192d;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 16px;
      margin-bottom: 16px;
    }
    .card h3 {
      margin: 0 0 12px 0;
      font-size: 14px;
      color: #7dd3fc;
      text-transform: uppercase;
      border-bottom: 1px solid #1e293b;
      padding-bottom: 8px;
    }
    .card-header-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      border-bottom: 1px solid #1e293b;
      padding-bottom: 8px;
      margin-bottom: 12px;
    }
    .card-header-row h3 {
      margin: 0;
      border-bottom: none;
      padding-bottom: 0;
    }
    .grid-2 {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    .grid-3 {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 12px;
    }
    label {
      display: block;
      font-size: 12px;
      color: #cbd5e1;
      margin-bottom: 4px;
    }
    input, textarea, select {
      width: 100%;
      padding: 9px 10px;
      border-radius: 6px;
      border: 1px solid #293b56;
      background: #08101e;
      color: #f8fafc;
      font-size: 14px;
    }
    textarea {
      min-height: 110px;
      resize: vertical;
    }
    .prancha-box {
      background: #091222;
      border: 1px solid #1e3a5f;
      border-radius: 8px;
      padding: 12px;
      margin-bottom: 14px;
    }
    .prancha-header {
      font-size: 12px;
      font-weight: bold;
      color: #7dd3fc;
      text-transform: uppercase;
      margin-bottom: 10px;
      padding-bottom: 5px;
      border-bottom: 1px solid #172842;
    }
    .foto-bloco {
      background: #0b1629;
      border: 1px solid #1e293b;
      border-radius: 6px;
      padding: 10px;
      margin-bottom: 10px;
    }
    .foto-bloco:last-child {
      margin-bottom: 0;
    }
    .foto-titulo {
      font-size: 13px;
      font-weight: bold;
      color: #38bdf8;
      margin-bottom: 8px;
    }
    .status-foto {
      font-size: 12px;
      color: #94a3b8;
      margin-top: 5px;
    }
    .btn-add-pagina {
      width: 100%;
      padding: 11px;
      margin-top: 4px;
      margin-bottom: 14px;
      border: 1px dashed #38bdf8;
      border-radius: 8px;
      background: #0c2742;
      color: #7dd3fc;
      font-size: 13px;
      font-weight: bold;
      cursor: pointer;
    }
    .btn-add-pagina:hover {
      background: #103559;
      color: #ffffff;
    }
    .btn-submit {
      width: 100%;
      padding: 14px;
      border: none;
      border-radius: 8px;
      background: #0284c7;
      color: #ffffff;
      font-size: 15px;
      font-weight: bold;
      cursor: pointer;
    }
    .btn-submit:hover {
      background: #0369a1;
    }
    .btn-sec {
      display: inline-block;
      padding: 8px 12px;
      border-radius: 6px;
      background: #1e293b;
      color: #e2e8f0;
      text-decoration: none;
      font-size: 13px;
      border: 1px solid #334155;
      cursor: pointer;
    }
    .btn-sec:hover {
      background: #273549;
    }
    .btn-fila {
      display: inline-block;
      padding: 8px 13px;
      border-radius: 6px;
      background: #0c2742;
      color: #7dd3fc;
      text-decoration: none;
      font-size: 13px;
      font-weight: bold;
      border: 1px solid #38bdf8;
    }
    .btn-fila:hover {
      background: #103559;
      color: #ffffff;
    }
    .btn-link-gerar {
      padding: 10px 14px;
      border-radius: 6px;
      background: #0c2742;
      color: #7dd3fc;
      border: 1px solid #38bdf8;
      font-size: 13px;
      font-weight: bold;
      cursor: pointer;
    }
    .btn-link-gerar:hover {
      background: #103559;
      color: #ffffff;
    }
    .link-box {
      margin-top: 12px;
      padding: 12px;
      border-radius: 6px;
      background: #08101e;
      border: 1px solid #0284c7;
    }
    .link-row {
      display: flex;
      gap: 8px;
      margin-top: 8px;
      flex-wrap: wrap;
    }
    .link-row input {
      flex: 1;
      min-width: 240px;
    }
    .aviso-ok {
      padding: 10px 14px;
      border-radius: 6px;
      background: #082f49;
      border: 1px solid #38bdf8;
      color: #e0f2fe;
      font-size: 13px;
      margin-bottom: 14px;
    }
    .fila-item {
      background: #091222;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 14px;
      margin-bottom: 12px;
    }
    .fila-topo {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 8px;
    }
    .fila-titulo {
      font-size: 15px;
      font-weight: bold;
      color: #f8fafc;
    }
    .badge {
      display: inline-block;
      padding: 3px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: bold;
      background: #0c2742;
      color: #7dd3fc;
      border: 1px solid #0284c7;
    }
    .badge.aplicado {
      background: #14261c;
      color: #86efac;
      border-color: #16a34a;
    }
    .fila-meta {
      font-size: 12px;
      color: #94a3b8;
      margin-bottom: 10px;
    }
    .fila-acoes {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      align-items: center;
    }
    .btn-usar {
      padding: 8px 14px;
      border: none;
      border-radius: 6px;
      background: #0284c7;
      color: #ffffff;
      font-size: 13px;
      font-weight: bold;
      cursor: pointer;
    }
    .btn-usar:hover {
      background: #0369a1;
    }
    .btn-excluir {
      padding: 8px 12px;
      border-radius: 6px;
      background: #1e293b;
      color: #cbd5e1;
      border: 1px solid #334155;
      font-size: 12px;
      cursor: pointer;
    }
    @media (max-width: 780px) {
      .layout { flex-direction: column; }
      .sidebar { width: 100%; border-right: none; border-bottom: 1px solid #1e293b; }
      .grid-2, .grid-3 { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-sigla">A.I.C</div>
        <div class="brand-sub">AGÊNCIA DE INVESTIGAÇÃO CHARLIE</div>
      </div>

      <div class="menu-label">Telas Principais</div>
      <a class="nav-btn {{ 'ativo' if aba == 'contratos' else '' }}" href="/contratos?modulo={{ modulo_atual | urlencode }}">CONTRATOS</a>
      <a class="nav-btn {{ 'ativo' if aba == 'fila' else '' }}" href="/fila?modulo={{ modulo_atual | urlencode }}">ACESSAR FILA ({{ pendentes_fila }})</a>
      <a class="nav-btn {{ 'ativo' if aba == 'relatorios' else '' }}" href="/relatorios?modulo={{ modulo_atual | urlencode }}">RELATÓRIOS</a>

      <div class="menu-label">Módulos Operacionais</div>
      {% for m in modulos %}
        <div class="mod-item {{ 'ativo' if m == modulo_atual else '' }}">{{ m }}</div>
      {% endfor %}
    </aside>

    <main class="main">
      <div class="topbar">
        <div class="topbar-title">
          A.I.C // {{ 'CONTRATOS' if aba == 'contratos' else ('FILA DE CLIENTES' if aba == 'fila' else 'RELATÓRIOS') }} // MÓDULO {{ modulo_atual | upper }}
        </div>
        <div class="topbar-actions">
          <a class="btn-fila" href="/fila?modulo={{ modulo_atual | urlencode }}">Acessar fila ({{ pendentes_fila }})</a>
          {% if aba == 'contratos' %}
            <a class="btn-sec" href="/relatorios?modulo={{ modulo_atual | urlencode }}">Ir para Relatórios</a>
          {% elif aba == 'fila' %}
            <a class="btn-sec" href="/contratos?modulo={{ modulo_atual | urlencode }}">Ir para Contratos</a>
          {% else %}
            <a class="btn-sec" href="/contratos?modulo={{ modulo_atual | urlencode }}">Ir para Contratos</a>
          {% endif %}
        </div>
      </div>

      {{ conteudo | safe }}
    </main>
  </div>
</body>
</html>
"""

FORM_CONTRATOS = """
{% if aviso_fila %}
  <div class="aviso-ok">{{ aviso_fila }}</div>
{% endif %}

<div class="card">
  <h3>Link de Cadastro para o Cliente</h3>
  <p style="margin: 0 0 10px 0; font-size: 13px; color: #cbd5e1;">
    Gere um link exclusivo para o cliente preencher apenas os dados cadastrais dele. Assim que ele enviar, o registro entra na sua fila.
  </p>
  <button type="button" class="btn-link-gerar" onclick="gerarLinkCliente()">Gerar link de formulário</button>

  <div id="area-link-cliente" class="link-box" style="display: none;">
    <label for="campo-link-cliente">Link gerado para envio ao cliente:</label>
    <div class="link-row">
      <input id="campo-link-cliente" type="text" readonly>
      <button type="button" class="btn-sec" onclick="copiarLinkCliente()">Copiar link</button>
    </div>
  </div>
</div>

<form method="post" action="/gerar-contrato">
  <div class="card">
    <h3>Módulo Operacional</h3>
    <label for="modulo_contrato">Módulo</label>
    <select id="modulo_contrato" name="modulo">
      {% for m in modulos %}
        <option value="{{ m }}" {{ 'selected' if m == dados_form.modulo else '' }}>{{ m }}</option>
      {% endfor %}
    </select>
  </div>

  <div class="card">
    <h3>1. Qualificação do Contratante (Empresa / PF)</h3>
    <div class="grid-2">
      <div>
        <label for="razao_social">Razão Social da Empresa / Nome Completo</label>
        <input id="razao_social" type="text" name="razao_social" value="{{ dados_form.razao_social }}" required>
      </div>
      <div>
        <label for="cnpj_cpf">CNPJ / CPF</label>
        <input id="cnpj_cpf" type="text" name="cnpj_cpf" value="{{ dados_form.cnpj_cpf }}">
      </div>
      <div>
        <label for="inscricao_estadual">Inscrição Estadual (se aplicável)</label>
        <input id="inscricao_estadual" type="text" name="inscricao_estadual" value="{{ dados_form.inscricao_estadual }}">
      </div>
      <div>
        <label for="logradouro">Sede / Logradouro e Número (Rua/Av., nº)</label>
        <input id="logradouro" type="text" name="logradouro" value="{{ dados_form.logradouro }}">
      </div>
      <div>
        <label for="bairro">Bairro</label>
        <input id="bairro" type="text" name="bairro" value="{{ dados_form.bairro }}">
      </div>
      <div>
        <label for="cidade_uf">Cidade / UF</label>
        <input id="cidade_uf" type="text" name="cidade_uf" value="{{ dados_form.cidade_uf or 'Piracicaba/SP' }}">
      </div>
      <div>
        <label for="cep">CEP</label>
        <input id="cep" type="text" name="cep" value="{{ dados_form.cep }}">
      </div>
      <div>
        <label for="telefone">Telefone / WhatsApp</label>
        <input id="telefone" type="text" name="telefone" value="{{ dados_form.telefone }}">
      </div>
      <div>
        <label for="email">E-mail</label>
        <input id="email" type="email" name="email" value="{{ dados_form.email }}">
      </div>
    </div>
  </div>

  <div class="card">
    <h3>Representante Legal da Empresa</h3>
    <div class="grid-2">
      <div>
        <label for="rep_nome">Nome Completo do Representante Legal</label>
        <input id="rep_nome" type="text" name="rep_nome" value="{{ dados_form.rep_nome }}">
      </div>
      <div>
        <label for="rep_cargo">Cargo / Função (ex.: Diretor / Sócio-Administrador)</label>
        <input id="rep_cargo" type="text" name="rep_cargo" value="{{ dados_form.rep_cargo }}">
      </div>
      <div>
        <label for="rep_nacionalidade">Nacionalidade</label>
        <input id="rep_nacionalidade" type="text" name="rep_nacionalidade" value="{{ dados_form.rep_nacionalidade or 'brasileiro(a)' }}">
      </div>
      <div>
        <label for="rep_estado_civil">Estado Civil</label>
        <input id="rep_estado_civil" type="text" name="rep_estado_civil" value="{{ dados_form.rep_estado_civil }}">
      </div>
      <div>
        <label for="rep_profissao">Profissão</label>
        <input id="rep_profissao" type="text" name="rep_profissao" value="{{ dados_form.rep_profissao }}">
      </div>
      <div>
        <label for="rep_cpf">CPF do Representante</label>
        <input id="rep_cpf" type="text" name="rep_cpf" value="{{ dados_form.rep_cpf }}">
      </div>
      <div>
        <label for="rep_rg">RG do Representante</label>
        <input id="rep_rg" type="text" name="rep_rg" value="{{ dados_form.rep_rg }}">
      </div>
    </div>
  </div>

  <div class="card">
    <h3>2. Objeto, Diárias e Prazo (Ajustáveis Conforme Necessidade), Honorários e Foro</h3>
    <div class="grid-2">
      <div>
        <label for="alvo_bem">Nome / Identificação do(s) Investigado(s) ou Bem</label>
        <input id="alvo_bem" type="text" name="alvo_bem" value="{{ dados_form.alvo_bem }}" required>
      </div>
      <div>
        <label for="valor_total">Valor Total Líquido R$ (ex.: 6800.00)</label>
        <input id="valor_total" type="text" name="valor_total" value="{{ dados_form.valor_total }}">
      </div>
    </div>
    <div class="grid-3" style="margin-top: 12px;">
      <div>
        <label for="diarias_ativas">Diárias (editável conforme o caso)</label>
        <input id="diarias_ativas" type="text" name="diarias_ativas" value="{{ dados_form.diarias_ativas or '7 diárias alternadas' }}">
      </div>
      <div>
        <label for="prazo_dias">Prazo / Janela (editável conforme o caso)</label>
        <input id="prazo_dias" type="text" name="prazo_dias" value="{{ dados_form.prazo_dias or '20 dias corridos' }}">
      </div>
      <div>
        <label for="carga_diaria">Turno / Limite por Diária (editável)</label>
        <input id="carga_diaria" type="text" name="carga_diaria" value="{{ dados_form.carga_diaria or 'até 8 horas por turno' }}">
      </div>
    </div>
    <div class="grid-2" style="margin-top: 12px;">
      <div>
        <label for="foro">Foro / Comarca</label>
        <input id="foro" type="text" name="foro" value="{{ dados_form.foro or 'Piracicaba/SP' }}">
      </div>
      <div>
        <label for="observacoes_contrato">Disposições / Ajustes de Prazo e Diárias do Caso</label>
        <input id="observacoes_contrato" type="text" name="observacoes_contrato" value="{{ dados_form.observacoes_contrato }}" placeholder="Ex.: prazo estendido conforme demanda, reembolso de km extra...">
      </div>
    </div>
  </div>

  <button class="btn-submit" type="submit">SALVAR E GERAR CONTRATO EM PDF</button>
</form>

<script>
  async function gerarLinkCliente() {
    const sel = document.getElementById("modulo_contrato");
    const modulo = sel ? sel.value : "Trabalhista";
    const resp = await fetch("/api/gerar-link-formulario", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ modulo })
    });
    if (!resp.ok) return;
    const data = await resp.json();
    const area = document.getElementById("area-link-cliente");
    const input = document.getElementById("campo-link-cliente");
    input.value = data.url;
    area.style.display = "block";
  }

  function copiarLinkCliente() {
    const input = document.getElementById("campo-link-cliente");
    if (!input || !input.value) return;
    navigator.clipboard.writeText(input.value).catch(() => {
      input.select();
      document.execCommand("copy");
    });
  }
</script>
"""

TELA_FILA = """
{% if aviso_fila %}
  <div class="aviso-ok">{{ aviso_fila }}</div>
{% endif %}

<div class="card">
  <div class="card-header-row">
    <h3>Fila de Formulários Enviados pelos Clientes</h3>
    {% if envios %}
      <form method="post" action="/fila/limpar-aplicados" style="margin: 0;">
        <button type="submit" class="btn-excluir">Limpar aplicados</button>
      </form>
    {% endif %}
  </div>
  {% if envios %}
    {% for item in envios %}
      <div class="fila-item">
        <div class="fila-topo">
          <div class="fila-titulo">{{ item.dados.razao_social or 'Cliente sem nome' }}</div>
          <span class="badge {{ 'aplicado' if item.status == 'aplicado' else '' }}">
            {{ 'APLICADO NO CONTRATO' if item.status == 'aplicado' else 'AGUARDANDO CONTRATO' }}
          </span>
        </div>
        <div class="fila-meta">
          Enviado em: {{ item.enviado_em }} | Módulo: {{ item.dados.modulo }} | CPF/CNPJ: {{ item.dados.cnpj_cpf or '-' }} | Alvo/Bem: {{ item.dados.alvo_bem or '-' }}
        </div>
        <div class="fila-acoes">
          <form method="post" action="/fila/{{ item.id }}/usar" style="margin: 0;">
            <button type="submit" class="btn-usar">Usar no contrato</button>
          </form>
          <form method="post" action="/fila/{{ item.id }}/excluir" style="margin: 0;">
            <button type="submit" class="btn-excluir">Remover</button>
          </form>
        </div>
      </div>
    {% endfor %}
  {% else %}
    <p style="margin: 0; font-size: 13px; color: #94a3b8;">
      Nenhum formulário enviado pelo cliente até o momento. Gere um link na tela de Contratos para compartilhar.
    </p>
  {% endif %}
</div>
"""

FORM_CLIENTE_PUBLICO = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>A.I.C // Formulário de Cadastro do Contratante</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Arial, sans-serif;
      background: #070d19;
      color: #e2e8f0;
      padding: 20px;
    }
    .box {
      max-width: 780px;
      margin: 0 auto;
    }
    .header {
      background: #0e192d;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 18px;
      margin-bottom: 16px;
      text-align: center;
    }
    .sigla {
      font-size: 24px;
      font-weight: bold;
      color: #38bdf8;
      letter-spacing: 2px;
    }
    .sub {
      font-size: 12px;
      color: #94a3b8;
      margin-top: 4px;
    }
    .card {
      background: #0e192d;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 16px;
      margin-bottom: 16px;
    }
    .card h3 {
      margin: 0 0 12px 0;
      font-size: 14px;
      color: #7dd3fc;
      text-transform: uppercase;
      border-bottom: 1px solid #1e293b;
      padding-bottom: 8px;
    }
    .grid-2 {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    label {
      display: block;
      font-size: 12px;
      color: #cbd5e1;
      margin-bottom: 4px;
    }
    input {
      width: 100%;
      padding: 9px 10px;
      border-radius: 6px;
      border: 1px solid #293b56;
      background: #08101e;
      color: #f8fafc;
      font-size: 14px;
    }
    .btn-enviar {
      width: 100%;
      padding: 14px;
      border: none;
      border-radius: 8px;
      background: #0284c7;
      color: #ffffff;
      font-size: 15px;
      font-weight: bold;
      cursor: pointer;
    }
    .btn-enviar:hover {
      background: #0369a1;
    }
    @media (max-width: 680px) {
      .grid-2 { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="box">
    <div class="header">
      <div class="sigla">A.I.C</div>
      <div class="sub">AGÊNCIA DE INVESTIGAÇÃO CHARLIE // FORMULÁRIO CADASTRAL DO CONTRATANTE</div>
    </div>

    <form method="post" action="/f/{{ token }}">
      <div class="card">
        <h3>1. Dados da Contratante (Empresa ou Pessoa Física)</h3>
        <div class="grid-2">
          <div>
            <label for="razao_social">Razão Social da Empresa / Nome Completo</label>
            <input id="razao_social" type="text" name="razao_social" required>
          </div>
          <div>
            <label for="cnpj_cpf">CNPJ / CPF</label>
            <input id="cnpj_cpf" type="text" name="cnpj_cpf" required>
          </div>
          <div>
            <label for="inscricao_estadual">Inscrição Estadual (se aplicável)</label>
            <input id="inscricao_estadual" type="text" name="inscricao_estadual">
          </div>
          <div>
            <label for="logradouro">Sede / Logradouro e Número (Rua/Av., nº)</label>
            <input id="logradouro" type="text" name="logradouro" required>
          </div>
          <div>
            <label for="bairro">Bairro</label>
            <input id="bairro" type="text" name="bairro" required>
          </div>
          <div>
            <label for="cidade_uf">Cidade / UF</label>
            <input id="cidade_uf" type="text" name="cidade_uf" required>
          </div>
          <div>
            <label for="cep">CEP</label>
            <input id="cep" type="text" name="cep">
          </div>
          <div>
            <label for="telefone">Telefone / WhatsApp</label>
            <input id="telefone" type="text" name="telefone" required>
          </div>
          <div>
            <label for="email">E-mail</label>
            <input id="email" type="email" name="email" required>
          </div>
        </div>
      </div>

      <div class="card">
        <h3>2. Representante Legal (se Pessoa Jurídica)</h3>
        <div class="grid-2">
          <div>
            <label for="rep_nome">Nome Completo do Representante Legal</label>
            <input id="rep_nome" type="text" name="rep_nome">
          </div>
          <div>
            <label for="rep_cargo">Cargo / Função (ex.: Diretor / Sócio-Administrador)</label>
            <input id="rep_cargo" type="text" name="rep_cargo">
          </div>
          <div>
            <label for="rep_nacionalidade">Nacionalidade</label>
            <input id="rep_nacionalidade" type="text" name="rep_nacionalidade" value="brasileiro(a)">
          </div>
          <div>
            <label for="rep_estado_civil">Estado Civil</label>
            <input id="rep_estado_civil" type="text" name="rep_estado_civil">
          </div>
          <div>
            <label for="rep_profissao">Profissão</label>
            <input id="rep_profissao" type="text" name="rep_profissao">
          </div>
          <div>
            <label for="rep_cpf">CPF do Representante</label>
            <input id="rep_cpf" type="text" name="rep_cpf">
          </div>
          <div>
            <label for="rep_rg">RG do Representante</label>
            <input id="rep_rg" type="text" name="rep_rg">
          </div>
        </div>
      </div>

      <div class="card">
        <h3>3. Identificação Inicial do Caso</h3>
        <label for="alvo_bem">Nome / Identificação do(s) Investigado(s) ou Bem</label>
        <input id="alvo_bem" type="text" name="alvo_bem" required>
      </div>

      <button class="btn-enviar" type="submit">ENVIAR DADOS</button>
    </form>
  </div>
</body>
</html>
"""

CONFIRMADO_CLIENTE_PUBLICO = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>A.I.C // Dados Recebidos</title>
  <style>
    body {
      margin: 0;
      font-family: Arial, sans-serif;
      background: #070d19;
      color: #e2e8f0;
      display: flex;
      align-items: center;
      justify-content: center;
      min-height: 100vh;
      padding: 20px;
    }
    .box {
      max-width: 520px;
      background: #0e192d;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 24px;
      text-align: center;
    }
    .sigla {
      font-size: 24px;
      font-weight: bold;
      color: #38bdf8;
      letter-spacing: 2px;
      margin-bottom: 10px;
    }
    p {
      font-size: 14px;
      color: #cbd5e1;
      line-height: 1.5;
    }
  </style>
</head>
<body>
  <div class="box">
    <div class="sigla">A.I.C</div>
    <h3>Dados cadastrais enviados com sucesso</h3>
    <p>Suas informações foram registradas com sigilo. Em breve a equipe dará andamento à elaboração do contrato.</p>
  </div>
</body>
</html>
"""

FORM_RELATORIOS = """
<form id="form-relatorio" method="post" action="/gerar-relatorio" enctype="multipart/form-data">
  <div class="card">
    <h3>Módulo Operacional</h3>
    <label for="modulo_relatorio">Módulo</label>
    <select id="modulo_relatorio" name="modulo">
      {% for m in modulos %}
        <option value="{{ m }}" {{ 'selected' if m == modulo_atual else '' }}>{{ m }}</option>
      {% endfor %}
    </select>
  </div>

  <div class="card">
    <h3>1. Ficha Técnica e Qualificação da Demanda</h3>
    <div class="grid-2">
      <div>
        <label for="contratante">Contratante / Razão Social</label>
        <input id="contratante" type="text" name="contratante" required>
      </div>
      <div>
        <label for="doc_contratante">CNPJ / CPF</label>
        <input id="doc_contratante" type="text" name="doc_contratante">
      </div>
      <div>
        <label for="rep_legal">Representante Legal (se Pessoa Jurídica)</label>
        <input id="rep_legal" type="text" name="rep_legal">
      </div>
      <div>
        <label for="alvo_objeto">Alvo / Investigado(a) / Objeto</label>
        <input id="alvo_objeto" type="text" name="alvo_objeto" required>
      </div>
      <div>
        <label for="periodo_diligencias">Período Apurado (ex.: 25/11 a 30/11)</label>
        <input id="periodo_diligencias" type="text" name="periodo_diligencias">
      </div>
      <div>
        <label for="protocolo_custom">Protocolo Interno (opcional — gerado automático se vazio)</label>
        <input id="protocolo_custom" type="text" name="protocolo_custom" placeholder="Ex.: AIC-20261204-TRAB">
      </div>
    </div>
  </div>

  <div class="card">
    <h3>3. Relato Circunstanciado e Factual dos Fatos Apurados</h3>
    <label for="relato">Relato Factual</label>
    <textarea id="relato" name="relato" rows="9" required>{{ texto_padrao }}</textarea>
  </div>

  <div class="card">
    <h3>5. Pranchas de Evidências Fotográficas (2 Fotos Uma Embaixo da Outra por Folha)</h3>
    <div id="pranchas-container"></div>
    <button type="button" class="btn-add-pagina" onclick="adicionarPaginaFotos()">
      [ + INSERIR NOVA FOLHA DE PRANCHA (2 FOTOS) ]
    </button>
  </div>

  <button id="btn-gerar-relatorio" class="btn-submit" type="submit">SALVAR E GERAR RELATÓRIO TÉCNICO EM PDF</button>
</form>

<script>
  let numeroPrancha = 0;
  let contadorFotos = 0;

  function atualizarEstadoFoto(indiceFoto) {
    const input = document.getElementById(`foto_${indiceFoto}`);
    const status = document.getElementById(`status_foto_${indiceFoto}`);
    if (!input || !status) return;
    if (input.files && input.files.length > 0) {
      const arq = input.files[0];
      const kb = Math.round(arq.size / 1024);
      status.textContent = `Selecionado: ${arq.name} (${kb} KB)`;
      status.style.color = "#38bdf8";
    } else {
      status.textContent = "Nenhuma imagem selecionada.";
      status.style.color = "#94a3b8";
    }
  }

  function criarBlocoFoto(indiceFoto, folhaNum, posNum) {
    const divFoto = document.createElement("div");
    divFoto.className = "foto-bloco";
    divFoto.innerHTML = `
      <div class="foto-titulo">Registro Fotográfico ${folhaNum}.${posNum} (Foto ${indiceFoto})</div>
      <div class="grid-2">
        <div>
          <label for="foto_${indiceFoto}">Selecionar Imagem (JPG/PNG)</label>
          <input id="foto_${indiceFoto}" type="file" name="foto_${indiceFoto}" accept="image/jpeg,image/png,image/webp,image/*" onchange="atualizarEstadoFoto(${indiceFoto})">
          <div id="status_foto_${indiceFoto}" class="status-foto">Nenhuma imagem selecionada.</div>
        </div>
        <div>
          <label for="data_hora_${indiceFoto}">Data / Hora / Endereço (legenda abaixo da foto)</label>
          <textarea id="data_hora_${indiceFoto}" name="data_hora_${indiceFoto}" rows="3" style="min-height: 68px;" placeholder="Ex.: 25 de nov. de 2026 15:07:49&#10;4699 Avenida das Ondas&#10;Jardim São Francisco - Piracicaba/SP"></textarea>
        </div>
      </div>
    `;
    return divFoto;
  }

  function adicionarPaginaFotos() {
    numeroPrancha += 1;
    const f1 = contadorFotos + 1;
    const f2 = contadorFotos + 2;
    contadorFotos += 2;

    const container = document.getElementById("pranchas-container");
    const prancha = document.createElement("div");
    prancha.className = "prancha-box";

    const cab = document.createElement("div");
    cab.className = "prancha-header";
    cab.textContent = `Prancha de Evidências Fotográficas — Folha ${numeroPrancha} (${numeroPrancha}.1 e ${numeroPrancha}.2)`;
    prancha.appendChild(cab);

    prancha.appendChild(criarBlocoFoto(f1, numeroPrancha, 1));
    prancha.appendChild(criarBlocoFoto(f2, numeroPrancha, 2));

    container.appendChild(prancha);
  }

  document.getElementById("form-relatorio").addEventListener("submit", function (ev) {
    const inputs = document.querySelectorAll('input[type="file"]');
    let totalSelecionados = 0;
    let totalVazios = 0;
    inputs.forEach((inp) => {
      if (inp.files && inp.files.length > 0) {
        totalSelecionados += 1;
        if (inp.files[0].size === 0) totalVazios += 1;
      }
    });
    if (totalSelecionados > 0 && totalVazios === totalSelecionados) {
      ev.preventDefault();
      alert("Os ficheiros selecionados vieram com tamanho 0 KB. Escolha uma imagem salva localmente no aparelho.");
    }
  });

  adicionarPaginaFotos();
</script>
"""

MESES_PT = {
    1: "janeiro",
    2: "fevereiro",
    3: "março",
    4: "abril",
    5: "maio",
    6: "junho",
    7: "julho",
    8: "agosto",
    9: "setembro",
    10: "outubro",
    11: "novembro",
    12: "dezembro",
}

COR_PRIMARIA = colors.HexColor("#0f172a")
COR_DESTAQUE = colors.HexColor("#0369a1")
COR_FUNDO_CAB = colors.HexColor("#f1f5f9")
COR_BORDA = colors.HexColor("#cbd5e1")
COR_TEXTO_SUAVE = colors.HexColor("#475569")


def dados_contrato_padrao(modulo: str = "Trabalhista") -> dict:
    return {
        "modulo": modulo if modulo in MODULOS else "Trabalhista",
        "razao_social": "",
        "cnpj_cpf": "",
        "inscricao_estadual": "",
        "logradouro": "",
        "bairro": "",
        "cidade_uf": "Piracicaba/SP",
        "cep": "",
        "telefone": "",
        "email": "",
        "rep_nome": "",
        "rep_cargo": "",
        "rep_nacionalidade": "brasileiro(a)",
        "rep_estado_civil": "",
        "rep_profissao": "",
        "rep_cpf": "",
        "rep_rg": "",
        "alvo_bem": "",
        "valor_total": "",
        "diarias_ativas": "7 diárias alternadas",
        "prazo_dias": "20 dias corridos",
        "carga_diaria": "até 8 horas por turno",
        "foro": "Piracicaba/SP",
        "observacoes_contrato": "",
    }


def render_pagina_principal(aba: str, modulo: str, conteudo: str):
    modulo_validado = modulo if modulo in MODULOS else "Trabalhista"
    return render_template_string(
        HTML_BASE,
        aba=aba,
        modulo_atual=modulo_validado,
        modulos=MODULOS,
        pendentes_fila=contar_pendentes_fila(),
        conteudo=conteudo,
    )


def data_extenso_br(dt: datetime) -> str:
    return f"{dt.day:02d} de {MESES_PT[dt.month]} de {dt.year}"


def parse_valor_moeda(valor_str: str) -> float | None:
    if not valor_str:
        return None
    limpo = re.sub(r"[^\d,\.]", "", valor_str.strip())
    if not limpo:
        return None
    if "," in limpo and "." in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return float(limpo)
    except ValueError:
        return None


def formatar_brl(quantia: float) -> str:
    s = f"{quantia:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def limpar_nome_arquivo(prefixo: str, identificador: str) -> str:
    limpo = re.sub(r"[^A-Za-z0-9_-]+", "_", (identificador or "").strip())[:35].strip("_")
    base = limpo if limpo else prefixo
    return f"{prefixo}_{base}.pdf"


def quebrar_linhas(c: canvas.Canvas, texto: str, largura_max: float, fonte: str, tamanho: float) -> list[str]:
    linhas = []
    for paragrafo in (texto or "").splitlines() or [""]:
        if not paragrafo.strip():
            linhas.append("")
            continue
        palavras = paragrafo.split(" ")
        atual = ""
        for p in palavras:
            teste = f"{atual} {p}".strip()
            if c.stringWidth(teste, fonte, tamanho) <= largura_max:
                atual = teste
            else:
                if atual:
                    linhas.append(atual)
                atual = p
        if atual:
            linhas.append(atual)
    return linhas


def desenhar_paragrafos_recuados(
    c: canvas.Canvas,
    texto: str,
    x_margem: float,
    y: float,
    largura_max: float,
    altura_linha: float = 15.0,
    fonte: str = "Helvetica",
    tamanho: float = 10.0,
    recuo: float = 28.0,
    margem_inferior: float = 55.0,
    on_nova_pagina=None,
) -> float:
    c.setFont(fonte, tamanho)
    c.setFillColor(colors.black)
    for paragrafo in (texto or "").splitlines() or [""]:
        if not paragrafo.strip():
            y -= altura_linha * 0.6
            continue
        palavras = paragrafo.split(" ")
        linha_atual = ""
        primeira = True
        for palavra in palavras:
            w_disp = largura_max - (recuo if primeira else 0.0)
            teste = f"{linha_atual} {palavra}".strip()
            if c.stringWidth(teste, fonte, tamanho) <= w_disp:
                linha_atual = teste
            else:
                if y < margem_inferior:
                    y = on_nova_pagina() if on_nova_pagina else (c.showPage() or A4[1] - margem_inferior)
                    c.setFont(fonte, tamanho)
                    c.setFillColor(colors.black)
                x_draw = x_margem + (recuo if primeira else 0.0)
                c.drawString(x_draw, y, linha_atual)
                y -= altura_linha
                primeira = False
                linha_atual = palavra
        if y < margem_inferior:
            y = on_nova_pagina() if on_nova_pagina else (c.showPage() or A4[1] - margem_inferior)
            c.setFont(fonte, tamanho)
            c.setFillColor(colors.black)
        x_draw = x_margem + (recuo if primeira else 0.0)
        c.drawString(x_draw, y, linha_atual)
        y -= altura_linha + 3.0
    return y


def preparar_imagem_bytes(dados: bytes) -> tuple[ImageReader, int, int] | None:
    if not dados or len(dados) < 16:
        return None
    try:
        img = PILImage.open(io.BytesIO(dados))
        img.load()
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        img.thumbnail((1400, 1400))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=85)
        out.seek(0)
        larg, alt = img.size
        if larg <= 0 or alt <= 0:
            return None
        return ImageReader(out), larg, alt
    except Exception:
        return None


def extrair_fotos_do_request(files, form) -> tuple[list[tuple[str, str, ImageReader, int, int]], list[str]]:
    itens_brutos: list[tuple[int, str, str, bytes]] = []
    falhas: list[str] = []
    ordem_extra = 10000

    for chave in files.keys():
        m = re.fullmatch(r"foto_(\d+)", chave)
        idx = int(m.group(1)) if m else ordem_extra
        if not m:
            ordem_extra += 1

        for arq in files.getlist(chave):
            if arq is None:
                continue
            nome_orig = arq.filename or chave
            try:
                arq.stream.seek(0)
                dados = arq.read()
            except Exception:
                dados = b""
            if dados and len(dados) >= 16:
                leg = form.get(f"data_hora_{idx}", "").strip() if m else ""
                itens_brutos.append((idx, nome_orig, leg, dados))
            elif arq.filename:
                falhas.append(f"{nome_orig} (sem conteúdo recebido)")

    itens_brutos.sort(key=lambda item: item[0])

    resultado = []
    folha_atual = 1
    pos_na_folha = 1
    for _, nome_orig, legenda, dados in itens_brutos:
        img_info = preparar_imagem_bytes(dados)
        if img_info is not None:
            reader, w_px, h_px = img_info
            titulo_reg = f"REGISTRO FOTOGRÁFICO {folha_atual}.{pos_na_folha}"
            resultado.append((titulo_reg, legenda, reader, w_px, h_px))
            if pos_na_folha == 1:
                pos_na_folha = 2
            else:
                pos_na_folha = 1
                folha_atual += 1
        else:
            falhas.append(f"{nome_orig} (formato não suportado pelo servidor)")

    return resultado, falhas


def montar_qualificacao_e_clausulas(dados: dict) -> tuple[str, list[tuple[str, str]]]:
    contratante = dados["razao_social"] or "CONTRATANTE"
    cnpj_cpf = dados["cnpj_cpf"] or "não informado"
    ie_parte = f", Inscrição Estadual nº {dados['inscricao_estadual']}" if dados["inscricao_estadual"] else ""
    endereco_parte = dados["logradouro"] or "não informado"
    bairro_parte = dados["bairro"] or "não informado"
    cidade_uf_parte = dados["cidade_uf"] or "Piracicaba/SP"
    cep_parte = dados["cep"] or "não informado"
    tel_parte = dados["telefone"] or "não informado"
    email_parte = dados["email"] or "não informado"

    if dados["rep_nome"]:
        rep_texto = (
            f", neste ato representada na forma de seu ato constitutivo por seu(sua) representante legal "
            f"{dados['rep_nome']}, nacionalidade {dados['rep_nacionalidade'] or 'brasileiro(a)'}, "
            f"estado civil {dados['rep_estado_civil'] or 'não informado'}, profissão {dados['rep_profissao'] or 'não informada'}, "
            f"cargo/função {dados['rep_cargo'] or 'Representante Legal'}, portador(a) do RG nº {dados['rep_rg'] or 'não informado'} "
            f"e inscrito(a) no CPF sob o nº {dados['rep_cpf'] or 'não informado'}."
        )
    else:
        rep_texto = "."

    qual_contratante = (
        f"CONTRATANTE: {contratante}, inscrito(a) no CNPJ/CPF sob o nº {cnpj_cpf}{ie_parte}, "
        f"com sede/endereço na {endereco_parte}, Bairro {bairro_parte}, Cidade/UF {cidade_uf_parte}, "
        f"CEP {cep_parte}, telefone {tel_parte}, e-mail {email_parte}{rep_texto}"
    )

    qual_contratado = (
        "CONTRATADO: Robert Moisés Eduardo da Silva, atuando sob o nome fantasia A.I.C - Agência de "
        "Investigação Charlie, detetive particular autônomo, inscrito no CPF sob o nº 333.356.558-77 e "
        "regularmente cadastrado como prestador autônomo junto à Prefeitura Municipal sob a Inscrição "
        "Municipal nº 687906, telefone (19) 99025-6320, e-mail charlie.investigacaosp@gmail.com. "
        "As partes acima qualificadas têm entre si justo e acertado o presente Contrato de Prestação de "
        "Serviços de Investigação Particular, regido pelas cláusulas e condições seguintes:"
    )

    modulo_upper = (dados["modulo"] or "Trabalhista").upper()
    desc_modulo = DESCRICAO_MODULO_CONTRATO.get(
        dados["modulo"],
        "diligências técnicas de investigação privada e coleta lícita de dados e informações",
    )
    alvo = dados["alvo_bem"] or "não informado"
    diarias_ativas = dados.get("diarias_ativas") or "7 diárias alternadas"
    prazo = dados.get("prazo_dias") or "20 dias corridos"
    carga_diaria = dados.get("carga_diaria") or "até 8 horas por turno"
    foro = dados.get("foro") or "Piracicaba/SP"

    valor_num = parse_valor_moeda(dados["valor_total"])
    if valor_num is not None:
        total_fmt = formatar_brl(valor_num)
        metade_fmt = formatar_brl(valor_num / 2.0)
        bloco_valores = (
            f"Pelos serviços descritos na Cláusula 1ª, o CONTRATANTE pagará ao CONTRATADO o valor "
            f"total líquido de R$ {total_fmt}, a ser quitado da seguinte forma:\n"
            f"• Sinal (50%): O valor de R$ {metade_fmt} no ato da assinatura deste instrumento, a título "
            f"de início das operações, reservas logísticas e cobertura de custos mobilizados;\n"
            f"• Saldo Remanescente (50%): O valor de R$ {metade_fmt} na metade do ciclo operacional "
            f"(ou na conclusão da etapa inicial de diligências), previamente à execução das etapas "
            f"seguintes e à entrega definitiva do Relatório Circunstanciado e das mídias coletadas."
        )
    else:
        total_raw = dados["valor_total"] or "a combinar"
        bloco_valores = (
            f"Pelos serviços descritos na Cláusula 1ª, o CONTRATANTE pagará ao CONTRATADO o valor "
            f"total líquido de R$ {total_raw}, a ser quitado da seguinte forma:\n"
            f"• Sinal (50%): 50% do valor ajustado no ato da assinatura deste instrumento, a título de "
            f"início das operações, reservas logísticas e cobertura de custos mobilizados;\n"
            f"• Saldo Remanescente (50%): 50% restantes na metade do ciclo operacional (ou na "
            f"conclusão da etapa inicial de diligências), previamente à execução das etapas seguintes "
            f"e à entrega definitiva do Relatório Circunstanciado e das mídias coletadas."
        )

    clausulas = [
        (
            "CLÁUSULA 1ª - DO OBJETO DA PRESTAÇÃO DE SERVIÇOS",
            f"O presente contrato tem por objeto a prestação de serviços técnicos de investigação particular "
            f"e coleta lícita de dados e informações pelo CONTRATADO em favor do CONTRATANTE, "
            f"consistindo especificamente em: {desc_modulo} (Módulo: {modulo_upper}), referente ao(à) "
            f"investigado(a)/objeto: {alvo}.\n"
            f"Parágrafo Único: A obrigação assumida pelo CONTRATADO é estritamente de meio, e não de "
            f"resultado, comprometendo-se a empregar toda a diligência técnica, recursos operacionais e "
            f"zelo profissional na busca dos fatos, sem garantir o desfecho específico desejado pelo CONTRATANTE."
        ),
        (
            "CLÁUSULA 2ª - DAS DIÁRIAS, PRAZO AJUSTÁVEL E ENTREGA",
            f"Os serviços serão executados no formato ajustado de {diarias_ativas}, dentro do prazo "
            f"estipulado de {prazo}, com turno de referência de {carga_diaria}, contados a partir da "
            f"confirmação do pagamento da primeira parcela (sinal) e do fornecimento das informações "
            f"iniciais indispensáveis pelo CONTRATANTE.\n"
            f"Parágrafo Primeiro: Tanto o prazo de execução/entrega quanto a quantidade e a alternância "
            f"das diárias poderão ser alterados, prorrogados, antecipados ou adequados conforme a "
            f"necessidade específica de cada caso e a conveniência das partes, mediante acordo formal "
            f"prévio (inclusive por registro escrito ou mensagem eletrônica) e eventual ajuste proporcional "
            f"de honorários e custos operacionais.\n"
            f"Parágrafo Segundo: A distribuição dos dias de campo entre semanas, dias úteis ou fins de "
            f"semana observará a dinâmica do caso e o sigilo operacional, podendo a entrega ocorrer "
            f"antecipadamente caso o objetivo seja atingido antes do término das diárias ou do prazo.\n"
            f"Parágrafo Terceiro: Ao término das diligências, o CONTRATADO entregará ao CONTRATANTE um "
            f"Relatório Circunstanciado e Factual contendo o registro objetivo das apurações realizadas, "
            f"acompanhado dos respectivos anexos (registros fotográficos, vídeos ou documentos obtidos "
            f"licitamente), conforme o art. 9º da Lei nº 13.432/2017."
        ),
        (
            "CLÁUSULA 3ª - DOS HONORÁRIOS, FORMA DE PAGAMENTO, LOGÍSTICA E NOTA FISCAL",
            f"{bloco_valores}\n"
            f"Parágrafo Primeiro: Os pagamentos deverão ser efetuados via transferência bancária ou PIX "
            f"para a chave 19989317739, servindo o comprovante bancário como recibo.\n"
            f"Parágrafo Segundo: Como prestador autônomo regularmente inscrito no cadastro municipal, "
            f"o CONTRATADO emitirá a respectiva Nota Fiscal de Serviços Eletrônica (NFS-e) referente aos "
            f"honorários recebidos. Caso o CONTRATANTE seja Pessoa Jurídica sujeita a retenções tributárias "
            f"na fonte (INSS, IRRF ou ISS), os respectivos encargos deverão ser acrescidos ou informados "
            f"previamente para preservação do valor líquido ajustado.\n"
            f"Parágrafo Terceiro: Os custos operacionais ordinários da praça/escopo cotado integram o "
            f"orçamento ajustado. Eventuais despesas extraordinárias ou decorrentes de alterações de "
            f"prazo, cronograma ou diárias solicitadas pelo CONTRATANTE (tais como diárias adicionais, "
            f"deslocamentos intermunicipais/interestaduais extras, quilometragem excedente, pedágios ou "
            f"estacionamentos adicionais, hospedagens fora da base ou emissão de certidões cartorárias "
            f"onerosas) serão comunicadas previamente ao CONTRATANTE e reembolsadas ou quitadas mediante "
            f"comprovação."
        ),
        (
            "CLÁUSULA 4ª - DA LEGALIDADE E LIMITES DA ATUAÇÃO",
            "O CONTRATADO atuará estritamente dentro dos limites estabelecidos pela Constituição Federal, "
            "pelo Código Penal e pela Lei nº 13.432/2017, sendo expressamente vedada a realização de "
            "quaisquer atos ilícitos, tais como interceptação telefônica ou telemática clandestina, "
            "invasão de domicílio, acesso não autorizado a sistemas informáticos privados, quebra de sigilo "
            "bancário ou fiscal sem ordem judicial, ou qualquer violação à intimidade que configure ilícito penal.\n"
            "Parágrafo Único: O CONTRATANTE declara expressamente possuir legítimo interesse jurídico, moral "
            "ou patrimonial na contratação da investigação, responsabilizando-se civil e criminalmente pela "
            "veracidade das informações fornecidas e pela destinação legal que vier a dar ao relatório e às "
            "provas entregues pelo CONTRATADO."
        ),
        (
            "CLÁUSULA 5ª - DO SIGILO ABSOLUTO E PROTEÇÃO DE DADOS (LGPD)",
            "As partes obrigam-se a manter o mais absoluto sigilo e confidencialidade sobre a existência "
            "deste contrato, a identidade dos envolvidos, os métodos empregados e todo o conteúdo apurado "
            "durante a investigação, nos termos do art. 10, inciso I, da Lei nº 13.432/2017 e da Lei Geral "
            "de Proteção de Dados Pessoais (Lei nº 13.709/2018 - LGPD).\n"
            "Parágrafo Único: O dever de sigilo subsistirá mesmo após o encerramento ou rescisão deste "
            "instrumento por prazo indeterminado, respondendo a parte infratora por perdas e danos "
            "decorrentes de eventual vazamento ou divulgação não autorizada, ressalvadas as hipóteses de "
            "requisição judicial ou exercício regular de direito em processo judicial ou administrativo."
        ),
        (
            "CLÁUSULA 6ª - DA RESCISÃO CONTRATUAL E INADIMPLEMENTO",
            "O presente contrato poderá ser rescindido por qualquer das partes mediante comunicação formal "
            "por escrito (inclusive por e-mail ou aplicativo de mensagens registrado neste contrato):\n"
            "• Por desistência do CONTRATANTE: Caso o CONTRATANTE desista da investigação após o início "
            "dos trabalhos ou mobilização logística, o valor pago a título de sinal (50%) não será "
            "restituído, destinando-se à remuneração das diligências executadas, reservas operacionais e "
            "planejamento;\n"
            "• Por atraso da segunda parcela: O atraso no pagamento do saldo remanescente autoriza o "
            "CONTRATADO a suspender temporariamente as diligências até a regularização financeira, "
            "prorrogando-se automaticamente o prazo de entrega na mesma proporção dos dias suspensos;\n"
            "• Por impossibilidade superveniente ou caso fortuito: Caso a execução se torne inviável por "
            "fato alheio à vontade das partes, o CONTRATADO prestará contas das diligências até então "
            "realizadas e entregará relatório parcial correspondente ao período trabalhado."
        ),
        (
            "CLÁUSULA 7ª - DO FORO",
            f"Para dirimir quaisquer controvérsias oriundas deste contrato, as partes elegem o Foro da "
            f"Comarca de {foro}, com renúncia expressa a qualquer outro, por mais privilegiado que seja. "
            f"E, por estarem assim justas e contratadas, as partes assinam o presente instrumento na "
            f"presença das testemunhas abaixo."
        ),
    ]

    if dados["observacoes"]:
        clausulas.append(("DISPOSIÇÕES COMPLEMENTARES", dados["observacoes"]))

    return f"{qual_contratante}\n\n{qual_contratado}", clausulas


@app.route("/", methods=["GET"])
def raiz():
    modulo = request.args.get("modulo", "Trabalhista")
    miolo = render_template_string(
        FORM_CONTRATOS,
        modulos=MODULOS,
        dados_form=dados_contrato_padrao(modulo),
        aviso_fila="",
    )
    return render_pagina_principal("contratos", modulo, miolo)


@app.route("/contratos", methods=["GET"])
def tela_contratos():
    modulo = request.args.get("modulo", "Trabalhista")
    miolo = render_template_string(
        FORM_CONTRATOS,
        modulos=MODULOS,
        dados_form=dados_contrato_padrao(modulo),
        aviso_fila="",
    )
    return render_pagina_principal("contratos", modulo, miolo)


@app.route("/api/gerar-link-formulario", methods=["POST"])
def api_gerar_link_formulario():
    corpo = request.get_json(silent=True) or {}
    modulo = corpo.get("modulo", "Trabalhista")
    token = criar_link_formulario(modulo)
    url_completa = url_for("formulario_cliente", token=token, _external=True)
    return {"token": token, "url": url_completa}


@app.route("/f/<token>", methods=["GET", "POST"])
def formulario_cliente(token: str):
    estado = carregar_estado_fila()
    link_info = estado.get("links", {}).get(token)
    if not link_info:
        return "<h3>Link de formulário inválido ou expirado.</h3>", 404

    if request.method == "POST":
        f = request.form
        registro = {
            "id": secrets.token_hex(6),
            "token": token,
            "enviado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "status": "pendente",
            "dados": {
                "modulo": link_info.get("modulo", "Trabalhista"),
                "razao_social": f.get("razao_social", "").strip(),
                "cnpj_cpf": f.get("cnpj_cpf", "").strip(),
                "inscricao_estadual": f.get("inscricao_estadual", "").strip(),
                "logradouro": f.get("logradouro", "").strip(),
                "bairro": f.get("bairro", "").strip(),
                "cidade_uf": f.get("cidade_uf", "").strip(),
                "cep": f.get("cep", "").strip(),
                "telefone": f.get("telefone", "").strip(),
                "email": f.get("email", "").strip(),
                "rep_nome": f.get("rep_nome", "").strip(),
                "rep_cargo": f.get("rep_cargo", "").strip(),
                "rep_nacionalidade": f.get("rep_nacionalidade", "brasileiro(a)").strip(),
                "rep_estado_civil": f.get("rep_estado_civil", "").strip(),
                "rep_profissao": f.get("rep_profissao", "").strip(),
                "rep_cpf": f.get("rep_cpf", "").strip(),
                "rep_rg": f.get("rep_rg", "").strip(),
                "alvo_bem": f.get("alvo_bem", "").strip(),
            },
        }
        estado["envios"].insert(0, registro)
        estado["links"][token]["usado"] = True
        salvar_estado_fila(estado)
        return render_template_string(CONFIRMADO_CLIENTE_PUBLICO)

    return render_template_string(FORM_CLIENTE_PUBLICO, token=token)


@app.route("/fila", methods=["GET"])
def tela_fila():
    modulo = request.args.get("modulo", "Trabalhista")
    limpos = request.args.get("limpos", "")
    aviso = ""
    if limpos:
        aviso = f"{limpos} registro(s) aplicado(s) removido(s) da fila."
    estado = carregar_estado_fila()
    miolo = render_template_string(TELA_FILA, envios=estado.get("envios", []), aviso_fila=aviso)
    return render_pagina_principal("fila", modulo, miolo)


@app.route("/fila/<item_id>/usar", methods=["POST"])
def usar_item_fila(item_id: str):
    estado = carregar_estado_fila()
    selecionado = None
    for item in estado.get("envios", []):
        if item.get("id") == item_id:
            item["status"] = "aplicado"
            selecionado = item
            break
    salvar_estado_fila(estado)

    if not selecionado:
        return redirect(url_for("tela_fila"))

    d = selecionado.get("dados", {})
    form_preenchido = dados_contrato_padrao(d.get("modulo", "Trabalhista"))
    for chave in form_preenchido:
        if chave in d and d[chave] is not None:
            form_preenchido[chave] = d[chave]

    miolo = render_template_string(
        FORM_CONTRATOS,
        modulos=MODULOS,
        dados_form=form_preenchido,
        aviso_fila=f"Dados de '{form_preenchido['razao_social'] or 'Cliente'}' transferidos para o contrato.",
    )
    return render_pagina_principal("contratos", form_preenchido["modulo"], miolo)


@app.route("/fila/<item_id>/excluir", methods=["POST"])
def excluir_item_fila(item_id: str):
    estado = carregar_estado_fila()
    estado["envios"] = [item for item in estado.get("envios", []) if item.get("id") != item_id]
    salvar_estado_fila(estado)
    return redirect(url_for("tela_fila"))


@app.route("/fila/limpar-aplicados", methods=["POST"])
def limpar_aplicados_fila():
    estado = carregar_estado_fila()
    envios_atuais = estado.get("envios", [])
    restantes = [item for item in envios_atuais if item.get("status") != "aplicado"]
    removidos = len(envios_atuais) - len(restantes)
    estado["envios"] = restantes
    salvar_estado_fila(estado)
    return redirect(url_for("tela_fila", limpos=removidos))


@app.route("/relatorios", methods=["GET"])
def tela_relatorios():
    modulo = request.args.get("modulo", "Trabalhista")
    miolo = render_template_string(
        FORM_RELATORIOS,
        modulos=MODULOS,
        modulo_atual=modulo if modulo in MODULOS else "Trabalhista",
        texto_padrao=TEXTO_PADRAO_RELATO,
    )
    return render_pagina_principal("relatorios", modulo, miolo)


@app.route("/gerar-contrato", methods=["POST"])
def gerar_contrato():
    f = request.form
    dados = {
        "modulo": f.get("modulo", "Trabalhista"),
        "razao_social": f.get("razao_social", "").strip(),
        "cnpj_cpf": f.get("cnpj_cpf", "").strip(),
        "inscricao_estadual": f.get("inscricao_estadual", "").strip(),
        "logradouro": f.get("logradouro", "").strip(),
        "bairro": f.get("bairro", "").strip(),
        "cidade_uf": f.get("cidade_uf", "").strip(),
        "cep": f.get("cep", "").strip(),
        "telefone": f.get("telefone", "").strip(),
        "email": f.get("email", "").strip(),
        "rep_nome": f.get("rep_nome", "").strip(),
        "rep_cargo": f.get("rep_cargo", "").strip(),
        "rep_nacionalidade": f.get("rep_nacionalidade", "").strip(),
        "rep_estado_civil": f.get("rep_estado_civil", "").strip(),
        "rep_profissao": f.get("rep_profissao", "").strip(),
        "rep_cpf": f.get("rep_cpf", "").strip(),
        "rep_rg": f.get("rep_rg", "").strip(),
        "alvo_bem": f.get("alvo_bem", "").strip(),
        "valor_total": f.get("valor_total", "").strip(),
        "diarias_ativas": f.get("diarias_ativas", "7 diárias alternadas").strip(),
        "prazo_dias": f.get("prazo_dias", "20 dias corridos").strip(),
        "carga_diaria": f.get("carga_diaria", "até 8 horas por turno").strip(),
        "foro": f.get("foro", "Piracicaba/SP").strip(),
        "observacoes": f.get("observacoes_contrato", "").strip(),
    }

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4
    m_esq = 45.0
    m_dir = 45.0
    m_sup = 45.0
    m_inf = 45.0
    util_w = largura - m_esq - m_dir

    def nova_pag():
        c.showPage()
        c.setFont("Helvetica", 9.5)
        return altura - m_sup

    logo_contrato = carregar_logo_pdf(max_largura=48.0, max_altura=34.0)
    y = altura - m_sup

    y = desenhar_banner_cabecalho(
        c=c,
        x=m_esq,
        y_topo=y,
        largura_banner=util_w,
        altura_banner=42.0,
        titulo="A.I.C - AGÊNCIA DE INVESTIGAÇÃO CHARLIE",
        subtitulo="(19) 99025-6320  |  charlie.investigacaosp@gmail.com",
        cor_fundo=COR_PRIMARIA,
        cor_borda=COR_PRIMARIA,
        logo_info=logo_contrato,
    )
    y -= 16.0

    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(largura / 2.0, y, "CONTRATO DE PRESTAÇÃO DE SERVIÇOS DE INVESTIGAÇÃO PARTICULAR")
    y -= 13
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(
        largura / 2.0,
        y,
        f"Instrumento Particular Regido pela Lei Federal nº 13.432/2017 e Código Civil Brasileiro | Módulo: {dados['modulo'].upper()}",
    )
    y -= 18

    c.setFont("Helvetica-Bold", 9.5)
    c.drawCentredString(largura / 2.0, y, "QUALIFICAÇÃO DAS PARTES CONTRATANTES")
    y -= 14

    qual_texto, clausulas = montar_qualificacao_e_clausulas(dados)
    y = desenhar_paragrafos_recuados(c, qual_texto, m_esq, y, util_w, 12.5, "Helvetica", 9, 0.0, m_inf, nova_pag)
    y -= 6

    for titulo_clausula, texto_clausula in clausulas:
        if y < m_inf + 34:
            y = nova_pag()
        c.setFont("Helvetica-Bold", 9.5)
        c.setFillColor(COR_PRIMARIA)
        c.drawString(m_esq, y, titulo_clausula)
        y -= 13
        c.setFillColor(colors.black)
        y = desenhar_paragrafos_recuados(c, texto_clausula, m_esq, y, util_w, 12.5, "Helvetica", 9, 0.0, m_inf, nova_pag)
        y -= 5

    if y < m_inf + 125:
        y = nova_pag()
    y -= 8
    agora = datetime.now()
    cidade_local = re.split(r"[/\-]", dados["foro"] or "Piracicaba")[0].strip()
    c.setFont("Helvetica", 9)
    c.drawCentredString(largura / 2.0, y, f"{cidade_local}, {data_extenso_br(agora)}.")
    y -= 34

    larg_col = (util_w - 24) / 2.0
    x_esq = m_esq
    x_dir = m_esq + larg_col + 24

    c.line(x_esq, y, x_esq + larg_col, y)
    c.line(x_dir, y, x_dir + larg_col, y)
    y -= 12

    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(x_esq, y, f"CONTRATANTE - {(dados['razao_social'] or 'CONTRATANTE')[:34]}")
    c.drawString(x_dir, y, "CONTRATADO - DETETIVE PARTICULAR")
    y -= 11

    c.setFont("Helvetica", 8.5)
    c.drawString(x_esq, y, f"CNPJ/CPF: {dados['cnpj_cpf'] or '-'}")
    c.drawString(x_dir, y, "Robert Moisés Eduardo da Silva | CPF: 333.356.558-77")
    y -= 11

    rep_resumo = f"Rep. Legal: {dados['rep_nome']}" + (f" (CPF: {dados['rep_cpf']})" if dados["rep_cpf"] else "")
    c.drawString(x_esq, y, rep_resumo[:48])
    c.drawString(x_dir, y, "A.I.C - Agência de Investigação Charlie (IM: 687906)")
    y -= 24

    if y < m_inf + 45:
        y = nova_pag()
    c.setFont("Helvetica", 8.5)
    c.drawString(x_esq, y, "Testemunha 1: ___________________________")
    c.drawString(x_dir, y, "Testemunha 2: ___________________________")
    y -= 12
    c.drawString(x_esq, y, "Nome: ___________________ CPF: __________")
    c.drawString(x_dir, y, "Nome: ___________________ CPF: __________")

    c.save()
    buffer.seek(0)
    nome_arq = limpar_nome_arquivo("Contrato_AIC", dados["razao_social"] or dados["alvo_bem"])
    return send_file(buffer, as_attachment=True, download_name=nome_arq, mimetype="application/pdf")


def renderizar_pdf_relatorio(
    dados: dict,
    fotos_preparadas: list[tuple[str, str, ImageReader, int, int]],
    total_paginas_final: int | None,
) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4

    m_esq = 45.0
    m_dir = 45.0
    m_inf = 45.0
    util_w = largura - m_esq - m_dir

    protocolo = dados["protocolo"]
    modulo = dados["modulo"]
    contratante = dados["contratante"]
    doc_contratante = dados["doc_contratante"]
    rep_legal = dados["rep_legal"]
    alvo_objeto = dados["alvo_objeto"]
    periodo = dados["periodo"]
    relato = dados["relato"]
    agora = dados["agora"]

    total_fotos = len(fotos_preparadas)
    total_folhas = (total_fotos + 1) // 2 if total_fotos > 0 else 0
    logo_relatorio = carregar_logo_pdf(max_largura=44.0, max_altura=28.0)

    def desenhar_cabecalho_rodape(pag_atual: int):
        prot_txt = f"PROTOCOLO: {protocolo}"
        desenhar_banner_cabecalho(
            c=c,
            x=m_esq,
            y_topo=altura - 14.0,
            largura_banner=util_w,
            altura_banner=36.0,
            titulo="A.I.C - AGÊNCIA DE INVESTIGAÇÃO CHARLIE",
            subtitulo="Investigação Particular  |  (19) 99025-6320  |  charlie.investigacaosp@gmail.com",
            cor_fundo=COR_PRIMARIA,
            cor_borda=COR_PRIMARIA,
            logo_info=logo_relatorio,
            texto_direita=prot_txt,
        )

        c.setStrokeColor(COR_BORDA)
        c.setLineWidth(0.7)
        c.line(m_esq, 34, largura - m_dir, 34)
        c.setFillColor(COR_TEXTO_SUAVE)
        c.setFont("Helvetica", 7.8)
        c.drawString(
            m_esq,
            22,
            "A.I.C - Agência de Investigação Charlie | Base Legal: Lei nº 13.432/2017 e LGPD (Lei nº 13.709/2018) | Sigilo Profissional",
        )
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(COR_PRIMARIA)
        tot_lbl = total_paginas_final if total_paginas_final else pag_atual
        c.drawRightString(largura - m_dir, 22, f"Página {pag_atual} de {tot_lbl}")
        c.setFillColor(colors.black)

    def desenhar_titulo_secao(y_pos: float, titulo_sec: str) -> float:
        c.setFillColor(COR_PRIMARIA)
        c.setFont("Helvetica-Bold", 10.0)
        c.drawString(m_esq, y_pos - 8, titulo_sec)
        c.setStrokeColor(COR_BORDA)
        c.setLineWidth(0.8)
        c.line(m_esq, y_pos - 13, largura - m_dir, y_pos - 13)
        c.setFillColor(colors.black)
        return y_pos - 22

    pag_num = 1
    desenhar_cabecalho_rodape(pag_num)

    def nova_pag() -> float:
        nonlocal pag_num
        c.showPage()
        pag_num += 1
        desenhar_cabecalho_rodape(pag_num)
        return altura - 66.0

    y = altura - 68.0

    c.setFillColor(COR_PRIMARIA)
    c.setFont("Helvetica-Bold", 12.5)
    c.drawCentredString(largura / 2.0, y, "RELATÓRIO CIRCUNSTANCIADO DE INVESTIGAÇÃO PARTICULAR")
    y -= 14
    c.setFillColor(COR_TEXTO_SUAVE)
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(
        largura / 2.0,
        y,
        "Instrumento Técnico Informativo nos termos do art. 9º da Lei Federal nº 13.432/2017  |  Normas ABNT NBR 14724 / NBR 6024",
    )
    y -= 13
    c.setFillColor(COR_DESTAQUE)
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(
        largura / 2.0,
        y,
        f"Natureza da Diligência: {modulo.upper()}   |   Protocolo Interno: {protocolo}",
    )
    y -= 18

    y = desenhar_titulo_secao(y, "1 FICHA TÉCNICA E QUALIFICAÇÃO DA DEMANDA")
    linhas_ficha = [
        ("CONTRATANTE:", f"{contratante} (CPF/CNPJ: {doc_contratante})"),
        ("REPRESENTANTE LEGAL:", rep_legal),
        ("ALVO/OBJETO:", alvo_objeto),
        ("PERÍODO APURADO:", periodo),
        ("DETETIVE RESPONSÁVEL:", "Robert Moisés Eduardo da Silva - CPF: 333.356.558-77 | Inscrição Municipal: 687906"),
    ]
    w_col_esq = 155.0
    w_col_dir = util_w - w_col_esq

    for rotulo, valor in linhas_ficha:
        linhas_val = quebrar_linhas(c, valor, w_col_dir - 12, "Helvetica", 9.0)
        alt_linha_tab = max(19.0, len(linhas_val) * 11.5 + 7.0)
        if y - alt_linha_tab < m_inf:
            y = nova_pag()
        y_base = y - alt_linha_tab

        c.setFillColor(COR_FUNDO_CAB)
        c.setStrokeColor(COR_BORDA)
        c.setLineWidth(0.6)
        c.rect(m_esq, y_base, w_col_esq, alt_linha_tab, stroke=1, fill=1)

        c.setFillColor(colors.white)
        c.rect(m_esq + w_col_esq, y_base, w_col_dir, alt_linha_tab, stroke=1, fill=1)

        c.setFillColor(COR_PRIMARIA)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(m_esq + 6, y - 12.5, rotulo)

        c.setFillColor(colors.black)
        c.setFont("Helvetica", 9.0)
        y_txt = y - 12.5
        for lv in linhas_val:
            c.drawString(m_esq + w_col_esq + 6, y_txt, lv)
            y_txt -= 11.5

        y = y_base

    y -= 14.0

    if y < m_inf + 70:
        y = nova_pag()
    y = desenhar_titulo_secao(y, "2 INVENTÁRIO E DISTRIBUIÇÃO DAS EVIDÊNCIAS FOTOGRÁFICAS")

    if total_folhas > 0:
        pag_ini_ev = 2
        pag_fim_ev = 1 + total_folhas
        dist_txt = (
            f"Página {pag_ini_ev}"
            if pag_ini_ev == pag_fim_ev
            else f"Da página {pag_ini_ev} até a página {pag_fim_ev}"
        )
    else:
        dist_txt = "Sem pranchas anexas"

    w_c1 = util_w * 0.34
    w_c2 = util_w * 0.33
    w_c3 = util_w - w_c1 - w_c2
    alt_cab_inv = 22.0
    alt_val_inv = 22.0

    y_cab_b = y - alt_cab_inv
    c.setFillColor(COR_FUNDO_CAB)
    c.setStrokeColor(COR_BORDA)
    c.setLineWidth(0.6)
    c.rect(m_esq, y_cab_b, w_c1, alt_cab_inv, stroke=1, fill=1)
    c.rect(m_esq + w_c1, y_cab_b, w_c2, alt_cab_inv, stroke=1, fill=1)
    c.rect(m_esq + w_c1 + w_c2, y_cab_b, w_c3, alt_cab_inv, stroke=1, fill=1)

    c.setFillColor(COR_PRIMARIA)
    c.setFont("Helvetica-Bold", 8.0)
    c.drawCentredString(m_esq + w_c1 / 2.0, y - 14, "TOTAL DE FOTOS ANEXADAS")
    c.drawCentredString(m_esq + w_c1 + w_c2 / 2.0, y - 14, "FOLHAS DE EVIDÊNCIAS")
    c.drawCentredString(m_esq + w_c1 + w_c2 + w_c3 / 2.0, y - 14, "DISTRIBUIÇÃO NAS PÁGINAS")

    y_val_b = y_cab_b - alt_val_inv
    c.setFillColor(colors.white)
    c.rect(m_esq, y_val_b, w_c1, alt_val_inv, stroke=1, fill=1)
    c.rect(m_esq + w_c1, y_val_b, w_c2, alt_val_inv, stroke=1, fill=1)
    c.rect(m_esq + w_c1 + w_c2, y_val_b, w_c3, alt_val_inv, stroke=1, fill=1)

    c.setFillColor(colors.black)
    c.setFont("Helvetica", 9.0)
    c.drawCentredString(m_esq + w_c1 / 2.0, y_cab_b - 14, f"{total_fotos} registro(s) fotográfico(s)")
    c.drawCentredString(m_esq + w_c1 + w_c2 / 2.0, y_cab_b - 14, f"{total_folhas} página(s) (até 2 por folha)")
    c.drawCentredString(m_esq + w_c1 + w_c2 + w_c3 / 2.0, y_cab_b - 14, dist_txt)

    y = y_val_b - 14.0

    if y < m_inf + 75:
        y = nova_pag()
    y = desenhar_titulo_secao(y, "3 RELATO CIRCUNSTANCIADO E FACTUAL DOS FATOS APURADOS")
    y = desenhar_paragrafos_recuados(c, relato, m_esq, y, util_w, 14.5, "Helvetica", 10.0, 28.0, m_inf, nova_pag)
    y -= 10.0

    if y < m_inf + 75:
        y = nova_pag()
    y = desenhar_titulo_secao(y, "4 METODOLOGIA, LICITUDE E CADEIA DE CUSTÓDIA")
    y = desenhar_paragrafos_recuados(
        c, TEXTO_METODOLOGIA_PADRAO, m_esq, y, util_w, 14.5, "Helvetica", 10.0, 28.0, m_inf, nova_pag
    )

    if fotos_preparadas:
        slot_w = util_w
        alt_barra_foto = 16.0
        alt_caixa_img = 212.0
        alt_caixa_leg = 40.0
        espaco_entre_fotos = 12.0
        folha_idx = 0

        for idx in range(0, len(fotos_preparadas), 2):
            folha_idx += 1
            y_topo = nova_pag()
            y_cursor = desenhar_titulo_secao(
                y_topo,
                f"5 PRANCHA DE EVIDÊNCIAS FOTOGRÁFICAS - FOLHA {folha_idx} (PÁGINA {pag_num})",
            )
            y_cursor -= 2.0

            par = fotos_preparadas[idx : idx + 2]
            for titulo_reg, legenda, reader, w_px, h_px in par:
                y_bar_b = y_cursor - alt_barra_foto
                c.setFillColor(COR_FUNDO_CAB)
                c.setStrokeColor(COR_BORDA)
                c.setLineWidth(0.6)
                c.rect(m_esq, y_bar_b, slot_w, alt_barra_foto, stroke=1, fill=1)
                c.setFillColor(COR_PRIMARIA)
                c.setFont("Helvetica-Bold", 8.5)
                c.drawString(m_esq + 6, y_cursor - 11.0, titulo_reg)

                y_img_b = y_bar_b - alt_caixa_img
                c.setFillColor(colors.white)
                c.setStrokeColor(COR_BORDA)
                c.setLineWidth(0.7)
                c.rect(m_esq, y_img_b, slot_w, alt_caixa_img, stroke=1, fill=1)

                pad = 4.0
                max_w = slot_w - 2 * pad
                max_h = alt_caixa_img - 2 * pad
                escala = min(max_w / float(w_px), max_h / float(h_px))
                draw_w = w_px * escala
                draw_h = h_px * escala
                x_img = m_esq + (slot_w - draw_w) / 2.0
                y_img = y_img_b + (alt_caixa_img - draw_h) / 2.0
                c.drawImage(reader, x_img, y_img, width=draw_w, height=draw_h)

                y_leg_b = y_img_b - alt_caixa_leg
                c.setFillColor(COR_FUNDO_CAB)
                c.setStrokeColor(COR_BORDA)
                c.rect(m_esq, y_leg_b, slot_w, alt_caixa_leg, stroke=1, fill=1)

                c.setFillColor(COR_PRIMARIA)
                c.setFont("Helvetica", 8.5)
                texto_leg = legenda if legenda else "Registro fotográfico coletado em via/local público."
                linhas_leg = quebrar_linhas(c, texto_leg, slot_w - 12, "Helvetica", 8.5)
                y_txt_leg = y_img_b - 12.0
                for ll in linhas_leg[:3]:
                    c.drawString(m_esq + 6, y_txt_leg, ll)
                    y_txt_leg -= 11.0

                y_cursor = y_leg_b - espaco_entre_fotos

    y_fim = nova_pag()
    y_fim -= 24.0
    c.setFillColor(colors.black)
    encerramento = (
        "Nada mais havendo a consignar, encerra-se o presente Relatório Circunstanciado, "
        "devidamente assinado pelo profissional responsável para que produza seus efeitos legais e probatórios."
    )
    y_fim = desenhar_paragrafos_recuados(
        c, encerramento, m_esq, y_fim, util_w, 15.0, "Helvetica", 10.0, 28.0, m_inf, nova_pag
    )
    y_fim -= 22.0

    c.setFont("Helvetica", 10.0)
    c.drawCentredString(largura / 2.0, y_fim, f"Piracicaba - SP, {data_extenso_br(agora)}.")
    y_fim -= 72.0

    larg_ass = 270.0
    x_ass = (largura - larg_ass) / 2.0
    c.setStrokeColor(COR_PRIMARIA)
    c.setLineWidth(0.9)
    c.line(x_ass, y_fim, x_ass + larg_ass, y_fim)
    y_fim -= 14.0

    c.setFillColor(COR_PRIMARIA)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawCentredString(largura / 2.0, y_fim, "Robert Moisés Eduardo da Silva")
    y_fim -= 13.0

    c.setFillColor(COR_TEXTO_SUAVE)
    c.setFont("Helvetica", 9.0)
    c.drawCentredString(largura / 2.0, y_fim, "Detetive Particular Responsável  |  Lei nº 13.432/2017")
    y_fim -= 12.0
    c.drawCentredString(largura / 2.0, y_fim, "A.I.C - Agência de Investigação Charlie | CPF: 333.356.558-77 | IM: 687906")

    c.save()
    buffer.seek(0)
    return buffer.getvalue()


@app.route("/gerar-relatorio", methods=["POST"])
def gerar_relatorio():
    f = request.form
    agora = datetime.now()
    modulo = f.get("modulo", "Trabalhista")
    cod_mod = CODIGOS_MODULO.get(modulo, "GER")
    protocolo = f.get("protocolo_custom", "").strip() or f"AIC-{agora.strftime('%Y%m%d')}-{cod_mod}"

    dados = {
        "modulo": modulo,
        "protocolo": protocolo,
        "contratante": f.get("contratante", "").strip() or "-",
        "doc_contratante": f.get("doc_contratante", "").strip() or "-",
        "rep_legal": f.get("rep_legal", "").strip() or "-",
        "alvo_objeto": f.get("alvo_objeto", "").strip() or "-",
        "periodo": f.get("periodo_diligencias", "").strip() or "-",
        "relato": f.get("relato", "").strip(),
        "agora": agora,
    }

    fotos_preparadas, falhas = extrair_fotos_do_request(request.files, f)

    if falhas and not fotos_preparadas:
        msg_falhas = "<br>".join(falhas)
        return (
            f"<h3>Não foi possível carregar as imagens enviadas</h3>"
            f"<p>{msg_falhas}</p>"
            f"<p><a href='/relatorios'>Voltar para Relatórios</a></p>"
        ), 400

    pdf_temp = renderizar_pdf_relatorio(dados, fotos_preparadas, None)
    total_pags = len(re.findall(rb"/Type\s*/Page\b", pdf_temp))
    if total_pags < 1:
        total_pags = 1

    pdf_final = renderizar_pdf_relatorio(dados, fotos_preparadas, total_pags)

    nome_arq = limpar_nome_arquivo(
        "Relatorio_Tecnico_AIC",
        dados["alvo_objeto"] if dados["alvo_objeto"] != "-" else dados["contratante"],
    )
    return send_file(io.BytesIO(pdf_final), as_attachment=True, download_name=nome_arq, mimetype="application/pdf")


if __name__ == "__main__":
    porta = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=porta)
