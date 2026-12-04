import io
import os
import re
from datetime import datetime
from flask import Flask, request, send_file, render_template_string
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

app = Flask(__name__)

MODULOS = [
    "Trabalhista",
    "Conjugal",
    "Paradeiro de Pessoas e Bens",
    "Antecedentes Criminais",
    "Investigação Social",
]

TEXTO_PADRAO_RELATO = (
    "No período indicado na ficha técnica, foram executadas diligências externas de "
    "observação sistemática e registro factual em vias públicas e locais de acesso "
    "público, com o objetivo de verificar as atividades desempenhadas pelo(a) "
    "investigado(a), consignando objetivamente horários, deslocamentos e condutas "
    "observadas, sem juízo de valor ou inferência subjetiva."
)

HTML_BASE = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>A.I.C // Sistema de Contratos e Relatórios - v5.2</title>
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
      min-height: 120px;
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
    }
    @media (max-width: 780px) {
      .layout { flex-direction: column; }
      .sidebar { width: 100%; border-right: none; border-bottom: 1px solid #1e293b; }
      .grid-2 { grid-template-columns: 1fr; }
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
      <a class="nav-btn {{ 'ativo' if aba == 'relatorios' else '' }}" href="/relatorios?modulo={{ modulo_atual | urlencode }}">RELATÓRIOS</a>

      <div class="menu-label">Módulos Operacionais</div>
      {% for m in modulos %}
        <div class="mod-item {{ 'ativo' if m == modulo_atual else '' }}">{{ m }}</div>
      {% endfor %}
    </aside>

    <main class="main">
      <div class="topbar">
        <div class="topbar-title">
          A.I.C // {{ 'CONTRATOS' if aba == 'contratos' else 'RELATÓRIOS' }} // MÓDULO {{ modulo_atual | upper }}
        </div>
        <div>
          {% if aba == 'contratos' %}
            <a class="btn-sec" href="/relatorios?modulo={{ modulo_atual | urlencode }}">Ir para Relatórios</a>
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
<form method="post" action="/gerar-contrato">
  <div class="card">
    <h3>Módulo Operacional</h3>
    <label for="modulo_contrato">Módulo</label>
    <select id="modulo_contrato" name="modulo">
      {% for m in modulos %}
        <option value="{{ m }}" {{ 'selected' if m == modulo_atual else '' }}>{{ m }}</option>
      {% endfor %}
    </select>
  </div>

  <div class="card">
    <h3>1. Qualificação do Contratante (Empresa / PF)</h3>
    <div class="grid-2">
      <div>
        <label for="razao_social">Razão Social da Empresa / Nome Completo</label>
        <input id="razao_social" type="text" name="razao_social" required>
      </div>
      <div>
        <label for="cnpj_cpf">CNPJ / CPF</label>
        <input id="cnpj_cpf" type="text" name="cnpj_cpf">
      </div>
      <div>
        <label for="logradouro">Sede / Logradouro e Número (Rua/Av., nº)</label>
        <input id="logradouro" type="text" name="logradouro">
      </div>
      <div>
        <label for="bairro">Bairro</label>
        <input id="bairro" type="text" name="bairro">
      </div>
      <div>
        <label for="cidade_uf">Cidade / UF</label>
        <input id="cidade_uf" type="text" name="cidade_uf" value="Piracicaba/SP">
      </div>
      <div>
        <label for="cep">CEP</label>
        <input id="cep" type="text" name="cep">
      </div>
      <div>
        <label for="telefone">Telefone / WhatsApp</label>
        <input id="telefone" type="text" name="telefone">
      </div>
      <div>
        <label for="email">E-mail</label>
        <input id="email" type="email" name="email">
      </div>
      <div>
        <label for="inscricao_estadual">Inscrição Estadual (se aplicável)</label>
        <input id="inscricao_estadual" type="text" name="inscricao_estadual">
      </div>
    </div>
  </div>

  <div class="card">
    <h3>Representante Legal da Empresa</h3>
    <div class="grid-2">
      <div>
        <label for="rep_nome">Nome Completo do Representante Legal</label>
        <input id="rep_nome" type="text" name="rep_nome">
      </div>
      <div>
        <label for="rep_cargo">Cargo / Função (ex.: Sócio-Administrador)</label>
        <input id="rep_cargo" type="text" name="rep_cargo">
      </div>
      <div>
        <label for="rep_nacionalidade">Nacionalidade</label>
        <input id="rep_nacionalidade" type="text" name="rep_nacionalidade" value="Brasileiro(a)">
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
    <h3>2. Objeto, Prazo, Honorários e Foro</h3>
    <div class="grid-2">
      <div>
        <label for="alvo_bem">Nome / Identificação do(s) Investigado(s) ou Bem</label>
        <input id="alvo_bem" type="text" name="alvo_bem" required>
      </div>
      <div>
        <label for="valor_total">Valor Total Líquido R$ (ex.: 2200.00)</label>
        <input id="valor_total" type="text" name="valor_total">
      </div>
      <div>
        <label for="prazo_dias">Prazo (ex.: 5 ou 5 (cinco))</label>
        <input id="prazo_dias" type="text" name="prazo_dias">
      </div>
      <div>
        <label for="foro">Foro</label>
        <input id="foro" type="text" name="foro" value="Piracicaba/SP">
      </div>
    </div>
    <div style="margin-top: 12px;">
      <label for="observacoes_contrato">Cláusulas / Condições Adicionais</label>
      <textarea id="observacoes_contrato" name="observacoes_contrato" rows="5"></textarea>
    </div>
  </div>

  <button class="btn-submit" type="submit">SALVAR E GERAR CONTRATO EM PDF</button>
</form>
"""

FORM_RELATORIOS = """
<form method="post" action="/gerar-relatorio" enctype="multipart/form-data">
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
    <h3>1. Dados do Contratante e Identificação do Caso</h3>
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
        <label for="periodo_diligencias">Período das Diligências (ex.: 10/11 a 15/11/2026)</label>
        <input id="periodo_diligencias" type="text" name="periodo_diligencias">
      </div>
    </div>
  </div>

  <div class="card">
    <h3>2. Relato Cronológico e Factual das Diligências (Editável)</h3>
    <label for="relato">Relato Factual</label>
    <textarea id="relato" name="relato" rows="8" required>{{ texto_padrao }}</textarea>
  </div>

  <div class="card">
    <h3>3. Pranchas de Evidências Fotográficas (2 Fotos do Mesmo Tamanho por Folha)</h3>
    <div id="pranchas-container"></div>
    <button type="button" class="btn-add-pagina" onclick="adicionarPaginaFotos()">
      [ + INSERIR NOVA PÁGINA DE FOTOS (2 FOTOS) ]
    </button>
  </div>

  <button class="btn-submit" type="submit">SALVAR E GERAR RELATÓRIO EM PDF</button>
</form>

<script>
  let numeroPrancha = 0;
  let contadorFotos = 0;

  function criarBlocoFoto(indiceFoto) {
    const divFoto = document.createElement("div");
    divFoto.className = "foto-bloco";
    divFoto.innerHTML = `
      <div class="foto-titulo">Foto ${indiceFoto}</div>
      <div class="grid-2">
        <div>
          <label for="foto_${indiceFoto}">Selecionar Imagem (JPG/PNG)</label>
          <input id="foto_${indiceFoto}" type="file" name="foto_${indiceFoto}" accept="image/*">
        </div>
        <div>
          <label for="data_hora_${indiceFoto}">Data / Hora (opcional)</label>
          <input id="data_hora_${indiceFoto}" type="text" name="data_hora_${indiceFoto}" placeholder="Ex.: 04/12/2026 14:20">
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
    cab.textContent = `Folha de Evidências #${numeroPrancha} — Fotos ${f1} e ${f2}`;
    prancha.appendChild(cab);

    prancha.appendChild(criarBlocoFoto(f1));
    prancha.appendChild(criarBlocoFoto(f2));

    container.appendChild(prancha);
  }

  // Inicia com 1 página (2 fotos: Foto 1 e Foto 2)
  adicionarPaginaFotos();
</script>
"""


def limpar_nome_arquivo(prefixo: str, identificador: str) -> str:
    limpo = re.sub(r"[^A-Za-z0-9_-]+", "_", (identificador or "").strip())[:35].strip("_")
    base = limpo if limpo else prefixo
    return f"{prefixo}_{base}.pdf"


def desenhar_texto_quebrado(
    c: canvas.Canvas,
    texto: str,
    x: float,
    y: float,
    largura_max: float,
    altura_linha: float,
    fonte: str = "Helvetica",
    tamanho: int = 10,
    margem_inferior: float = 45,
    on_nova_pagina=None,
) -> float:
    c.setFont(fonte, tamanho)
    for paragrafo in (texto or "").splitlines() or [""]:
        palavras = paragrafo.split(" ")
        linha_atual = ""
        for palavra in palavras:
            teste = f"{linha_atual} {palavra}".strip()
            if c.stringWidth(teste, fonte, tamanho) <= largura_max:
                linha_atual = teste
            else:
                if y < margem_inferior:
                    if on_nova_pagina:
                        y = on_nova_pagina()
                    else:
                        c.showPage()
                        y = A4[1] - margem_inferior
                    c.setFont(fonte, tamanho)
                c.drawString(x, y, linha_atual)
                y -= altura_linha
                linha_atual = palavra
        if y < margem_inferior:
            if on_nova_pagina:
                y = on_nova_pagina()
            else:
                c.showPage()
                y = A4[1] - margem_inferior
            c.setFont(fonte, tamanho)
        c.drawString(x, y, linha_atual)
        y -= altura_linha
    return y


def preparar_imagem_pdf(file_storage) -> tuple[ImageReader, int, int] | None:
    if not file_storage or not file_storage.filename:
        return None
    dados = file_storage.read()
    if not dados:
        return None
    img = PILImage.open(io.BytesIO(dados))
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((1400, 1400))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    out.seek(0)
    larg, alt = img.size
    return ImageReader(out), larg, alt


def extrair_fotos_do_request(files, form) -> list[tuple[int, str, ImageReader, int, int]]:
    indices = set()
    for chave in files.keys():
        m = re.fullmatch(r"foto_(\d+)", chave)
        if m:
            indices.add(int(m.group(1)))

    resultado = []
    for idx in sorted(indices):
        arq = files.get(f"foto_{idx}")
        legenda = form.get(f"data_hora_{idx}", "").strip()
        img_info = preparar_imagem_pdf(arq)
        if img_info is not None:
            reader, w_px, h_px = img_info
            resultado.append((idx, legenda, reader, w_px, h_px))
    return resultado


@app.route("/", methods=["GET"])
def raiz():
    modulo = request.args.get("modulo", "Trabalhista")
    if modulo not in MODULOS:
        modulo = "Trabalhista"
    miolo = render_template_string(FORM_CONTRATOS, modulos=MODULOS, modulo_atual=modulo)
    return render_template_string(HTML_BASE, aba="contratos", modulo_atual=modulo, modulos=MODULOS, conteudo=miolo)


@app.route("/contratos", methods=["GET"])
def tela_contratos():
    modulo = request.args.get("modulo", "Trabalhista")
    if modulo not in MODULOS:
        modulo = "Trabalhista"
    miolo = render_template_string(FORM_CONTRATOS, modulos=MODULOS, modulo_atual=modulo)
    return render_template_string(HTML_BASE, aba="contratos", modulo_atual=modulo, modulos=MODULOS, conteudo=miolo)


@app.route("/relatorios", methods=["GET"])
def tela_relatorios():
    modulo = request.args.get("modulo", "Trabalhista")
    if modulo not in MODULOS:
        modulo = "Trabalhista"
    miolo = render_template_string(
        FORM_RELATORIOS,
        modulos=MODULOS,
        modulo_atual=modulo,
        texto_padrao=TEXTO_PADRAO_RELATO,
    )
    return render_template_string(HTML_BASE, aba="relatorios", modulo_atual=modulo, modulos=MODULOS, conteudo=miolo)


@app.route("/gerar-contrato", methods=["POST"])
def gerar_contrato():
    f = request.form
    modulo = f.get("modulo", "Trabalhista")
    razao_social = f.get("razao_social", "").strip()
    cnpj_cpf = f.get("cnpj_cpf", "").strip()
    logradouro = f.get("logradouro", "").strip()
    bairro = f.get("bairro", "").strip()
    cidade_uf = f.get("cidade_uf", "").strip()
    cep = f.get("cep", "").strip()
    telefone = f.get("telefone", "").strip()
    email = f.get("email", "").strip()
    inscricao_estadual = f.get("inscricao_estadual", "").strip()

    rep_nome = f.get("rep_nome", "").strip()
    rep_cargo = f.get("rep_cargo", "").strip()
    rep_nacionalidade = f.get("rep_nacionalidade", "").strip()
    rep_estado_civil = f.get("rep_estado_civil", "").strip()
    rep_profissao = f.get("rep_profissao", "").strip()
    rep_cpf = f.get("rep_cpf", "").strip()
    rep_rg = f.get("rep_rg", "").strip()

    alvo_bem = f.get("alvo_bem", "").strip()
    valor_total = f.get("valor_total", "").strip()
    prazo_dias = f.get("prazo_dias", "").strip()
    foro = f.get("foro", "Piracicaba/SP").strip()
    observacoes = f.get("observacoes_contrato", "").strip()

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4
    margem = 45
    util_w = largura - 2 * margem

    def nova_pag():
        c.showPage()
        c.setFont("Helvetica", 10)
        return altura - margem

    y = altura - margem
    c.setFont("Helvetica-Bold", 14)
    c.drawString(margem, y, f"A.I.C - CONTRATO DE PRESTAÇÃO DE SERVIÇOS ({modulo.upper()})")
    y -= 18
    c.setFont("Helvetica", 9)
    c.drawString(margem, y, f"Agência de Investigação Charlie | Data de emissão: {datetime.now().strftime('%d/%m/%Y')}")
    y -= 24

    secoes = [
        (
            "1. QUALIFICAÇÃO DO CONTRATANTE",
            f"Razão Social / Nome: {razao_social or '-'}\n"
            f"CNPJ / CPF: {cnpj_cpf or '-'} | Inscrição Estadual: {inscricao_estadual or '-'}\n"
            f"Endereço: {logradouro or '-'} - Bairro: {bairro or '-'}\n"
            f"Cidade/UF: {cidade_uf or '-'} | CEP: {cep or '-'}\n"
            f"Telefone/WhatsApp: {telefone or '-'} | E-mail: {email or '-'}",
        ),
        (
            "REPRESENTANTE LEGAL",
            f"Nome: {rep_nome or '-'} | Cargo/Função: {rep_cargo or '-'}\n"
            f"Nacionalidade: {rep_nacionalidade or '-'} | Estado Civil: {rep_estado_civil or '-'} | Profissão: {rep_profissao or '-'}\n"
            f"CPF: {rep_cpf or '-'} | RG: {rep_rg or '-'}",
        ),
        (
            "2. OBJETO, PRAZO, HONORÁRIOS E FORO",
            f"Investigado(s) / Objeto / Bem: {alvo_bem or '-'}\n"
            f"Valor Total Líquido (R$): {valor_total or '-'} | Prazo: {prazo_dias or '-'}\n"
            f"Foro: {foro or 'Piracicaba/SP'}",
        ),
    ]
    if observacoes:
        secoes.append(("CLÁUSULAS E OBSERVAÇÕES ADICIONAIS", observacoes))

    for titulo_sec, corpo_sec in secoes:
        if y < margem + 40:
            y = nova_pag()
        c.setFont("Helvetica-Bold", 10)
        c.setFillColor(colors.HexColor("#0f172a"))
        c.drawString(margem, y, titulo_sec)
        y -= 15
        c.setFillColor(colors.black)
        y = desenhar_texto_quebrado(c, corpo_sec, margem, y, util_w, 14, "Helvetica", 10, margem, nova_pag)
        y -= 12

    c.save()
    buffer.seek(0)
    nome_arq = limpar_nome_arquivo("contrato", razao_social or alvo_bem)
    return send_file(buffer, as_attachment=True, download_name=nome_arq, mimetype="application/pdf")


@app.route("/gerar-relatorio", methods=["POST"])
def gerar_relatorio():
    f = request.form
    modulo = f.get("modulo", "Trabalhista")
    contratante = f.get("contratante", "").strip()
    doc_contratante = f.get("doc_contratante", "").strip()
    rep_legal = f.get("rep_legal", "").strip()
    alvo_objeto = f.get("alvo_objeto", "").strip()
    periodo = f.get("periodo_diligencias", "").strip()
    relato = f.get("relato", "").strip()

    fotos_preparadas = extrair_fotos_do_request(request.files, f)

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4
    margem = 45
    util_w = largura - 2 * margem

    def nova_pag():
        c.showPage()
        c.setFont("Helvetica", 10)
        return altura - margem

    y = altura - margem
    c.setFont("Helvetica-Bold", 14)
    c.drawString(margem, y, f"A.I.C - RELATÓRIO DE DILIGÊNCIAS ({modulo.upper()})")
    y -= 20

    cab_texto = (
        f"1. Contratante / Razão Social: {contratante or '-'} | CNPJ/CPF: {doc_contratante or '-'}\n"
        f"Representante Legal: {rep_legal or '-'}\n"
        f"Alvo / Investigado(a) / Objeto: {alvo_objeto or '-'} | Período: {periodo or '-'}"
    )
    y = desenhar_texto_quebrado(c, cab_texto, margem, y, util_w, 14, "Helvetica", 10, margem, nova_pag)
    y -= 10

    if y < margem + 30:
        y = nova_pag()
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margem, y, "2. RELATO CRONOLÓGICO E FACTUAL DAS DILIGÊNCIAS")
    y -= 16
    y = desenhar_texto_quebrado(c, relato, margem, y, util_w, 14, "Helvetica", 10, margem, nova_pag)

    # Pranchas de evidências fotográficas: 2 fotos do mesmo tamanho por folha
    if fotos_preparadas:
        slot_w = util_w
        img_max_h = 235

        for idx in range(0, len(fotos_preparadas), 2):
            c.showPage()
            y_topo = altura - margem
            c.setFont("Helvetica-Bold", 12)
            c.drawString(margem, y_topo, f"3. PRANCHA DE EVIDÊNCIAS FOTOGRÁFICAS ({modulo.upper()})")
            y_cursor = y_topo - 22

            par = fotos_preparadas[idx : idx + 2]
            for num_foto, legenda, reader, w_px, h_px in par:
                c.setFont("Helvetica-Bold", 10)
                info_leg = f" — {legenda}" if legenda else ""
                c.drawString(margem, y_cursor, f"Foto {num_foto}{info_leg}")
                y_img_top = y_cursor - 10

                escala = min(slot_w / float(w_px), img_max_h / float(h_px))
                draw_w = w_px * escala
                draw_h = h_px * escala
                x_img = margem + (slot_w - draw_w) / 2.0
                y_img = y_img_top - draw_h

                c.drawImage(reader, x_img, y_img, width=draw_w, height=draw_h)
                y_cursor = y_img - 20

    c.save()
    buffer.seek(0)
    nome_arq = limpar_nome_arquivo("relatorio", alvo_objeto or contratante)
    return send_file(buffer, as_attachment=True, download_name=nome_arq, mimetype="application/pdf")


if __name__ == "__main__":
    porta = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=porta)
