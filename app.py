import io
import os
import re
from datetime import datetime
from flask import Flask, request, send_file, render_template_string
from PIL import Image as PILImage, ImageOps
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

HTML_BASE = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>A.I.C // Sistema de Contratos e Relatórios - ABNT</title>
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
        <label for="inscricao_estadual">Inscrição Estadual (se aplicável)</label>
        <input id="inscricao_estadual" type="text" name="inscricao_estadual">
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
        <label for="prazo_dias">Prazo (ex.: 5 dias úteis)</label>
        <input id="prazo_dias" type="text" name="prazo_dias" value="5 dias úteis">
      </div>
      <div>
        <label for="foro">Foro / Comarca</label>
        <input id="foro" type="text" name="foro" value="Piracicaba/SP">
      </div>
    </div>
    <div style="margin-top: 12px;">
      <label for="observacoes_contrato">Disposições / Observações Adicionais (opcional)</label>
      <textarea id="observacoes_contrato" name="observacoes_contrato" rows="3" placeholder="Opcional: adicione condições extras se necessário..."></textarea>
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
    <h3>1. Ficha Técnica e Identificação do Caso</h3>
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
    <h3>2. Relato Circunstanciado e Factual dos Fatos Apurados</h3>
    <label for="relato">Relato Factual</label>
    <textarea id="relato" name="relato" rows="9" required>{{ texto_padrao }}</textarea>
  </div>

  <div class="card">
    <h3>3. Pranchas de Evidências Fotográficas (2 Fotos por Folha)</h3>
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
          <label for="foto_${indiceFoto}">Selecionar Imagem (JPG/PNG/WEBP)</label>
          <input id="foto_${indiceFoto}" type="file" name="foto_${indiceFoto}" accept="image/*">
        </div>
        <div>
          <label for="data_hora_${indiceFoto}">Data / Hora / Local (opcional)</label>
          <input id="data_hora_${indiceFoto}" type="text" name="data_hora_${indiceFoto}" placeholder="Ex.: 25 de nov. de 2026 15:18:54">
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


def desenhar_texto_abnt(
    c: canvas.Canvas,
    texto: str,
    x_margem: float,
    y: float,
    largura_max: float,
    altura_linha: float = 18.0,
    fonte: str = "Helvetica",
    tamanho: int = 12,
    recuo_primeira_linha: float = 35.4,
    margem_inferior: float = 57.0,
    on_nova_pagina=None,
) -> float:
    c.setFont(fonte, tamanho)
    for paragrafo in (texto or "").splitlines() or [""]:
        palavras = paragrafo.split(" ")
        linha_atual = ""
        primeira_linha = True

        for palavra in palavras:
            x_linha = x_margem + (recuo_primeira_linha if primeira_linha else 0.0)
            w_linha = largura_max - (recuo_primeira_linha if primeira_linha else 0.0)
            teste = f"{linha_atual} {palavra}".strip()
            if c.stringWidth(teste, fonte, tamanho) <= w_linha:
                linha_atual = teste
            else:
                if y < margem_inferior:
                    if on_nova_pagina:
                        y = on_nova_pagina()
                    else:
                        c.showPage()
                        y = A4[1] - margem_inferior
                    c.setFont(fonte, tamanho)
                x_draw = x_margem + (recuo_primeira_linha if primeira_linha else 0.0)
                c.drawString(x_draw, y, linha_atual)
                y -= altura_linha
                primeira_linha = False
                linha_atual = palavra

        if y < margem_inferior:
            if on_nova_pagina:
                y = on_nova_pagina()
            else:
                c.showPage()
                y = A4[1] - margem_inferior
            c.setFont(fonte, tamanho)

        x_draw = x_margem + (recuo_primeira_linha if primeira_linha else 0.0)
        c.drawString(x_draw, y, linha_atual)
        y -= altura_linha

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
        img.thumbnail((1200, 1200))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=82)
        out.seek(0)
        larg, alt = img.size
        if larg <= 0 or alt <= 0:
            return None
        return ImageReader(out), larg, alt
    except Exception:
        return None


def extrair_fotos_do_request(files, form) -> list[tuple[str, str, ImageReader, int, int]]:
    itens_brutos: list[tuple[int, str, bytes]] = []
    ordem_extra = 10000

    for chave in files.keys():
        m = re.fullmatch(r"foto_(\d+)", chave)
        idx = int(m.group(1)) if m else ordem_extra
        if not m:
            ordem_extra += 1

        for arq in files.getlist(chave):
            if arq is None:
                continue
            try:
                arq.stream.seek(0)
                dados = arq.read()
            except Exception:
                dados = b""
            if dados and len(dados) >= 16:
                leg = form.get(f"data_hora_{idx}", "").strip() if m else ""
                itens_brutos.append((idx, leg, dados))

    itens_brutos.sort(key=lambda item: item[0])

    resultado = []
    folha_atual = 1
    pos_na_folha = 1
    for _, legenda, dados in itens_brutos:
        img_info = preparar_imagem_bytes(dados)
        if img_info is not None:
            reader, w_px, h_px = img_info
            identificacao = f"Registro Fotográfico {folha_atual}.{pos_na_folha}"
            fonte_legenda = (
                f"Fonte: Acervo técnico A.I.C — {legenda}"
                if legenda
                else "Fonte: Acervo técnico A.I.C (diligência em via/local público)"
            )
            resultado.append((identificacao, fonte_legenda, reader, w_px, h_px))
            if pos_na_folha == 1:
                pos_na_folha = 2
            else:
                pos_na_folha = 1
                folha_atual += 1

    return resultado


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
    prazo = dados["prazo_dias"] or "5 dias úteis"
    foro = dados["foro"] or "Piracicaba/SP"

    valor_num = parse_valor_moeda(dados["valor_total"])
    if valor_num is not None:
        total_fmt = formatar_brl(valor_num)
        metade_fmt = formatar_brl(valor_num / 2.0)
        bloco_valores = (
            f"Pelos serviços descritos na Cláusula 1ª, o CONTRATANTE pagará ao CONTRATADO o valor "
            f"total líquido de R$ {total_fmt}, a ser quitado da seguinte forma:\n"
            f"• Sinal (50%): O valor de R$ {metade_fmt} no ato da assinatura deste instrumento, a título "
            f"de início das operações e cobertura de custos mobilizados;\n"
            f"• Saldo Remanescente (50%): O valor de R$ {metade_fmt} na data de conclusão dos trabalhos, "
            f"previamente à entrega definitiva do Relatório Circunstanciado e das mídias coletadas."
        )
    else:
        total_raw = dados["valor_total"] or "a combinar"
        bloco_valores = (
            f"Pelos serviços descritos na Cláusula 1ª, o CONTRATANTE pagará ao CONTRATADO o valor "
            f"total líquido de R$ {total_raw}, a ser quitado da seguinte forma:\n"
            f"• Sinal (50%): 50% do valor ajustado no ato da assinatura deste instrumento, a título de "
            f"início das operações e cobertura de custos mobilizados;\n"
            f"• Saldo Remanescente (50%): 50% restantes na data de conclusão dos trabalhos, previamente à "
            f"entrega definitiva do Relatório Circunstanciado e das mídias coletadas."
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
            "CLÁUSULA 2ª - DO PRAZO DE EXECUÇÃO E ENTREGA",
            f"Os serviços ora contratados serão executados no prazo estimado de {prazo}, contados a "
            f"partir da confirmação do pagamento da primeira parcela (sinal) e do fornecimento das "
            f"informações iniciais indispensáveis pelo CONTRATANTE.\n"
            f"Parágrafo Único: Ao término das diligências, o CONTRATADO entregará ao CONTRATANTE um "
            f"Relatório Circunstanciado e Factual contendo o registro objetivo das apurações realizadas, "
            f"acompanhado dos respectivos anexos (registros fotográficos, vídeos ou documentos obtidos "
            f"licitamente), conforme o art. 9º da Lei nº 13.432/2017."
        ),
        (
            "CLÁUSULA 3ª - DOS HONORÁRIOS, FORMA DE PAGAMENTO E NOTA FISCAL",
            f"{bloco_valores}\n"
            f"Parágrafo Primeiro: Os pagamentos deverão ser efetuados via transferência bancária ou PIX "
            f"para a chave 19989317739, servindo o comprovante bancário como recibo.\n"
            f"Parágrafo Segundo: Como prestador autônomo regularmente inscrito no cadastro municipal, "
            f"o CONTRATADO emitirá a respectiva Nota Fiscal de Serviços Eletrônica (NFS-e) referente aos "
            f"honorários recebidos. Caso o CONTRATANTE seja Pessoa Jurídica sujeita a retenções tributárias "
            f"na fonte (INSS, IRRF ou ISS), os respectivos encargos deverão ser acrescidos ou informados "
            f"previamente para preservação do valor líquido ajustado.\n"
            f"Parágrafo Terceiro: Eventuais despesas extraordinárias não previstas no escopo inicial "
            f"(tais como viagens intermunicipais/interestaduais, pedágios de longa distância, hospedagens "
            f"ou emissão de certidões cartorárias onerosas) somente serão realizadas mediante autorização "
            f"prévia do CONTRATANTE e reembolsadas mediante apresentação de comprovantes."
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
            "CLÁUSULA 6ª - DA RESCISÃO CONTRATUAL",
            "O presente contrato poderá ser rescindido por qualquer das partes mediante comunicação formal "
            "por escrito (inclusive por e-mail ou aplicativo de mensagens registrado neste contrato):\n"
            "• Por desistência do CONTRATANTE: Caso o CONTRATANTE desista da investigação após o início "
            "dos trabalhos, o valor pago a título de sinal (50%) não será restituído, destinando-se à "
            "remuneração das horas técnicas já empregadas, planejamento operacional e mobilização;\n"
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
        "prazo_dias": f.get("prazo_dias", "").strip(),
        "foro": f.get("foro", "Piracicaba/SP").strip(),
        "observacoes": f.get("observacoes_contrato", "").strip(),
    }

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4
    m_esq = 85.0
    m_dir = 57.0
    m_sup = 85.0
    m_inf = 57.0
    util_w = largura - m_esq - m_dir

    def nova_pag():
        c.showPage()
        c.setFont("Helvetica", 12)
        return altura - m_sup

    y = altura - m_sup
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(largura / 2.0, y, "A.I.C - AGÊNCIA DE INVESTIGAÇÃO CHARLIE")
    y -= 15
    c.setFont("Helvetica", 10)
    c.drawCentredString(largura / 2.0, y, "(19) 99025-6320 | charlie.investigacaosp@gmail.com")
    y -= 18
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(largura / 2.0, y, "CONTRATO DE PRESTAÇÃO DE SERVIÇOS DE INVESTIGAÇÃO PARTICULAR")
    y -= 15
    c.setFont("Helvetica", 10)
    c.drawCentredString(
        largura / 2.0,
        y,
        f"Lei Federal nº 13.432/2017 e Código Civil | Módulo: {dados['modulo'].upper()}",
    )
    y -= 22

    c.setFont("Helvetica-Bold", 12)
    c.drawString(m_esq, y, "QUALIFICAÇÃO DAS PARTES CONTRATANTES")
    y -= 18

    qual_texto, clausulas = montar_qualificacao_e_clausulas(dados)
    y = desenhar_texto_abnt(c, qual_texto, m_esq, y, util_w, 18.0, "Helvetica", 12, 35.4, m_inf, nova_pag)
    y -= 10

    for titulo_clausula, texto_clausula in clausulas:
        if y < m_inf + 36:
            y = nova_pag()
        c.setFont("Helvetica-Bold", 12)
        c.setFillColor(colors.HexColor("#0f172a"))
        c.drawString(m_esq, y, titulo_clausula)
        y -= 18
        c.setFillColor(colors.black)
        y = desenhar_texto_abnt(c, texto_clausula, m_esq, y, util_w, 18.0, "Helvetica", 12, 35.4, m_inf, nova_pag)
        y -= 8

    if y < m_inf + 130:
        y = nova_pag()
    y -= 10
    agora = datetime.now()
    cidade_local = re.split(r"[/\-]", dados["foro"] or "Piracicaba")[0].strip()
    c.setFont("Helvetica", 12)
    c.drawCentredString(largura / 2.0, y, f"{cidade_local}, {data_extenso_br(agora)}.")
    y -= 42

    larg_col = (util_w - 24) / 2.0
    x_esq = m_esq
    x_dir = m_esq + larg_col + 24

    c.line(x_esq, y, x_esq + larg_col, y)
    c.line(x_dir, y, x_dir + larg_col, y)
    y -= 14

    c.setFont("Helvetica-Bold", 10)
    c.drawString(x_esq, y, f"CONTRATANTE - {(dados['razao_social'] or 'CONTRATANTE')[:34]}")
    c.drawString(x_dir, y, "CONTRATADO - DETETIVE PARTICULAR")
    y -= 13

    c.setFont("Helvetica", 10)
    c.drawString(x_esq, y, f"CNPJ/CPF: {dados['cnpj_cpf'] or '-'}")
    c.drawString(x_dir, y, "Robert Moisés Eduardo da Silva | CPF: 333.356.558-77")
    y -= 13

    rep_resumo = f"Rep. Legal: {dados['rep_nome']}" + (f" (CPF: {dados['rep_cpf']})" if dados["rep_cpf"] else "")
    c.drawString(x_esq, y, rep_resumo[:48])
    c.drawString(x_dir, y, "A.I.C - Agência de Investigação Charlie (IM: 687906)")
    y -= 28

    if y < m_inf + 50:
        y = nova_pag()
    c.setFont("Helvetica", 10)
    c.drawString(x_esq, y, "Testemunha 1: ___________________________")
    c.drawString(x_dir, y, "Testemunha 2: ___________________________")
    y -= 14
    c.drawString(x_esq, y, "Nome: ___________________ CPF: __________")
    c.drawString(x_dir, y, "Nome: ___________________ CPF: __________")

    c.save()
    buffer.seek(0)
    nome_arq = limpar_nome_arquivo("Contrato_AIC", dados["razao_social"] or dados["alvo_bem"])
    return send_file(buffer, as_attachment=True, download_name=nome_arq, mimetype="application/pdf")


@app.route("/gerar-relatorio", methods=["POST"])
def gerar_relatorio():
    f = request.form
    agora = datetime.now()
    modulo = f.get("modulo", "Trabalhista")
    cod_mod = CODIGOS_MODULO.get(modulo, "GER")
    protocolo = f.get("protocolo_custom", "").strip() or f"AIC-{agora.strftime('%Y%m%d')}-{cod_mod}"

    contratante = f.get("contratante", "").strip() or "-"
    doc_contratante = f.get("doc_contratante", "").strip() or "-"
    rep_legal = f.get("rep_legal", "").strip() or "-"
    alvo_objeto = f.get("alvo_objeto", "").strip() or "-"
    periodo = f.get("periodo_diligencias", "").strip() or "-"
    relato = f.get("relato", "").strip()

    fotos_preparadas = extrair_fotos_do_request(request.files, f)
    total_fotos = len(fotos_preparadas)
    total_folhas = (total_fotos + 1) // 2 if total_fotos > 0 else 0

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4

    # Margens ABNT (NBR 14724): superior e esquerda 3 cm (85 pt), inferior e direita 2 cm (57 pt)
    m_esq = 85.0
    m_dir = 57.0
    m_sup = 85.0
    m_inf = 57.0
    util_w = largura - m_esq - m_dir

    def desenhar_cabecalho_e_rodape_abnt(num_pag_atual: int):
        c.setFont("Helvetica", 10)
        c.drawString(m_esq, altura - 34, "A.I.C - AGÊNCIA DE INVESTIGAÇÃO CHARLIE")
        c.drawRightString(largura - m_dir, altura - 34, f"Protocolo: {protocolo}")
        c.setFont("Helvetica", 10)
        c.drawString(m_esq, altura - 47, "Tel.: (19) 99025-6320 | E-mail: charlie.investigacaosp@gmail.com")
        c.line(m_esq, altura - 53, largura - m_dir, altura - 53)

        c.line(m_esq, 38, largura - m_dir, 38)
        c.setFont("Helvetica", 10)
        c.drawString(m_esq, 24, "Lei nº 13.432/2017 | LGPD (Lei nº 13.709/2018)")
        c.drawRightString(largura - m_dir, 24, str(num_pag_atual))

    pag_num = 1
    desenhar_cabecalho_e_rodape_abnt(pag_num)

    def nova_pag():
        nonlocal pag_num
        c.showPage()
        pag_num += 1
        desenhar_cabecalho_e_rodape_abnt(pag_num)
        return altura - m_sup

    y = altura - m_sup
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(largura / 2.0, y, "RELATÓRIO CIRCUNSTANCIADO DE INVESTIGAÇÃO PARTICULAR")
    y -= 18
    c.setFont("Helvetica", 10)
    c.drawCentredString(
        largura / 2.0,
        y,
        f"Instrumento técnico informativo — Art. 9º da Lei nº 13.432/2017 | Natureza: {modulo.upper()}",
    )
    y -= 24

    # 1 FICHA TÉCNICA E QUALIFICAÇÃO DA DEMANDA (NBR 6024)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(m_esq, y, "1 FICHA TÉCNICA E QUALIFICAÇÃO DA DEMANDA")
    y -= 18

    ficha_linhas = (
        f"Contratante: {contratante} (CPF/CNPJ: {doc_contratante})\n"
        f"Representante legal: {rep_legal}\n"
        f"Alvo/objeto: {alvo_objeto}\n"
        f"Período apurado: {periodo}\n"
        f"Detetive responsável: Robert Moisés Eduardo da Silva — CPF: 333.356.558-77 | Inscrição Municipal: 687906"
    )
    y = desenhar_texto_abnt(c, ficha_linhas, m_esq, y, util_w, 16.0, "Helvetica", 12, 0.0, m_inf, nova_pag)
    y -= 12

    # 2 INVENTÁRIO E DISTRIBUIÇÃO DAS EVIDÊNCIAS FOTOGRÁFICAS
    if y < m_inf + 70:
        y = nova_pag()
    c.setFont("Helvetica-Bold", 12)
    c.drawString(m_esq, y, "2 INVENTÁRIO E DISTRIBUIÇÃO DAS EVIDÊNCIAS FOTOGRÁFICAS")
    y -= 18
    inv_texto = (
        f"Total de fotos anexadas: {total_fotos} registro(s) fotográfico(s). "
        f"Folhas de evidências: {total_folhas} folha(s) (até 2 fotos por folha, dimensão padronizada)."
    )
    y = desenhar_texto_abnt(c, inv_texto, m_esq, y, util_w, 18.0, "Helvetica", 12, 35.4, m_inf, nova_pag)
    y -= 12

    # 3 RELATO CIRCUNSTANCIADO E FACTUAL DOS FATOS APURADOS
    if y < m_inf + 70:
        y = nova_pag()
    c.setFont("Helvetica-Bold", 12)
    c.drawString(m_esq, y, "3 RELATO CIRCUNSTANCIADO E FACTUAL DOS FATOS APURADOS")
    y -= 18
    y = desenhar_texto_abnt(c, relato, m_esq, y, util_w, 18.0, "Helvetica", 12, 35.4, m_inf, nova_pag)
    y -= 12

    # 4 METODOLOGIA, LICITUDE E CADEIA DE CUSTÓDIA
    if y < m_inf + 70:
        y = nova_pag()
    c.setFont("Helvetica-Bold", 12)
    c.drawString(m_esq, y, "4 METODOLOGIA, LICITUDE E CADEIA DE CUSTÓDIA")
    y -= 18
    y = desenhar_texto_abnt(c, TEXTO_METODOLOGIA_PADRAO, m_esq, y, util_w, 18.0, "Helvetica", 12, 35.4, m_inf, nova_pag)

    # 5 PRANCHAS DE EVIDÊNCIAS FOTOGRÁFICAS (2 slots padrão por folha, ABNT)
    if fotos_preparadas:
        slot_w = util_w
        slot_h = 212.0
        espaco_titulo = 14.0
        espaco_fonte = 13.0
        espaco_entre_slots = 16.0
        folha_idx = 0

        for idx in range(0, len(fotos_preparadas), 2):
            folha_idx += 1
            y_topo = nova_pag()
            c.setFont("Helvetica-Bold", 12)
            c.drawString(m_esq, y_topo, f"5 PRANCHA DE EVIDÊNCIAS FOTOGRÁFICAS — FOLHA {folha_idx}")
            y_cursor = y_topo - 20

            par = fotos_preparadas[idx : idx + 2]
            for identificacao, fonte_legenda, reader, w_px, h_px in par:
                c.setFont("Helvetica-Bold", 10)
                c.drawString(m_esq, y_cursor, identificacao[:100])
                y_box_top = y_cursor - espaco_titulo
                y_box_bottom = y_box_top - slot_h

                c.setStrokeColor(colors.HexColor("#94a3b8"))
                c.setLineWidth(0.75)
                c.rect(m_esq, y_box_bottom, slot_w, slot_h, stroke=1, fill=0)

                pad = 4.0
                max_w = slot_w - 2 * pad
                max_h = slot_h - 2 * pad
                escala = min(max_w / float(w_px), max_h / float(h_px))
                draw_w = w_px * escala
                draw_h = h_px * escala
                x_img = m_esq + (slot_w - draw_w) / 2.0
                y_img = y_box_bottom + (slot_h - draw_h) / 2.0

                c.drawImage(reader, x_img, y_img, width=draw_w, height=draw_h)

                y_fonte = y_box_bottom - espaco_fonte
                c.setFont("Helvetica", 10)
                c.drawString(m_esq, y_fonte, fonte_legenda[:105])

                y_cursor = y_fonte - espaco_entre_slots

    # 6 ENCERRAMENTO E RESPONSABILIDADE TÉCNICA (página própria)
    y = nova_pag()
    c.setFont("Helvetica-Bold", 12)
    c.drawString(m_esq, y, "6 ENCERRAMENTO E RESPONSABILIDADE TÉCNICA")
    y -= 24

    encerramento = (
        "Nada mais havendo a consignar, encerra-se o presente Relatório Circunstanciado, "
        "devidamente assinado pelo profissional responsável para que produza seus efeitos legais e probatórios."
    )
    y = desenhar_texto_abnt(c, encerramento, m_esq, y, util_w, 18.0, "Helvetica", 12, 35.4, m_inf, nova_pag)
    y -= 22
    c.setFont("Helvetica", 12)
    c.drawCentredString(largura / 2.0, y, f"Piracicaba - SP, {data_extenso_br(agora)}.")
    y -= 64

    larg_ass = 280
    x_ass = (largura - larg_ass) / 2.0
    c.line(x_ass, y, x_ass + larg_ass, y)
    y -= 15
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(largura / 2.0, y, "Robert Moisés Eduardo da Silva")
    y -= 14
    c.setFont("Helvetica", 10)
    c.drawCentredString(largura / 2.0, y, "Detetive Particular Responsável — Lei nº 13.432/2017")
    y -= 13
    c.drawCentredString(largura / 2.0, y, "A.I.C - Agência de Investigação Charlie | CPF: 333.356.558-77 | IM: 687906")

    c.save()
    buffer.seek(0)
    nome_arq = limpar_nome_arquivo("Relatorio_AIC", alvo_objeto if alvo_objeto != "-" else contratante)
    return send_file(buffer, as_attachment=True, download_name=nome_arq, mimetype="application/pdf")


if __name__ == "__main__":
    porta = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=porta)
