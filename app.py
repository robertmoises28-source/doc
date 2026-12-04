import io
import os
import re
from datetime import datetime
from flask import Flask, request, send_file, render_template_string
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

app = Flask(__name__)

ESTILO_BASE = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ titulo_pagina }}</title>
  <style>
    * { box-sizing: border-box; }
    body {
      font-family: Arial, sans-serif;
      background: #0b1120;
      color: #e2e8f0;
      margin: 0;
      padding: 16px;
    }
    .container {
      max-width: 640px;
      margin: 0 auto;
      background: #111827;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 20px;
    }
    .nav {
      display: flex;
      gap: 10px;
      margin-bottom: 20px;
    }
    .nav a {
      flex: 1;
      text-align: center;
      text-decoration: none;
      padding: 10px 12px;
      border-radius: 8px;
      font-weight: bold;
      color: #cbd5e1;
      background: #1e293b;
      border: 1px solid #334155;
    }
    .nav a.ativo {
      background: #0284c7;
      color: #ffffff;
      border-color: #38bdf8;
    }
    h2 {
      margin: 0 0 14px 0;
      font-size: 20px;
      color: #f8fafc;
    }
    label {
      display: block;
      margin-top: 12px;
      margin-bottom: 5px;
      font-size: 14px;
      color: #cbd5e1;
    }
    input, textarea, select {
      width: 100%;
      padding: 10px;
      border-radius: 8px;
      border: 1px solid #334155;
      background: #0f172a;
      color: #f8fafc;
      font-size: 15px;
    }
    textarea {
      resize: vertical;
      min-height: 120px;
    }
    button {
      width: 100%;
      margin-top: 18px;
      padding: 13px;
      border: none;
      border-radius: 8px;
      background: #0284c7;
      color: #ffffff;
      font-size: 16px;
      font-weight: bold;
      cursor: pointer;
    }
    button:hover {
      background: #0369a1;
    }
  </style>
</head>
<body>
  <div class="container">
    <nav class="nav">
      <a href="/relatorios" class="{{ 'ativo' if aba == 'relatorios' else '' }}">Relatórios</a>
      <a href="/contratos" class="{{ 'ativo' if aba == 'contratos' else '' }}">Contratos</a>
    </nav>
    {{ conteudo | safe }}
  </div>
</body>
</html>
"""

FORM_RELATORIOS = """
<h2>Gerador de Relatório em PDF</h2>
<form method="post" action="/gerar-relatorio">
  <label for="titulo">Título do Relatório</label>
  <input id="titulo" type="text" name="titulo" value="Relatório Operacional" required>

  <label for="referencia">Referência / Caso / Data</label>
  <input id="referencia" type="text" name="referencia" value="{{ data_hoje }}" required>

  <label for="descricao">Detalhes e Observações</label>
  <textarea id="descricao" name="descricao" rows="8" placeholder="Digite os fatos, horários, locais e conclusões..." required></textarea>

  <button type="submit">Baixar Relatório em PDF</button>
</form>
"""

FORM_CONTRATOS = """
<h2>Gerador de Contrato em PDF</h2>
<form method="post" action="/gerar-contrato">
  <label for="contratante">Nome do Contratante</label>
  <input id="contratante" type="text" name="contratante" placeholder="Nome completo ou razão social" required>

  <label for="documento_parte">CPF / CNPJ do Contratante</label>
  <input id="documento_parte" type="text" name="documento_parte" placeholder="000.000.000-00 ou 00.000.000/0001-00">

  <label for="objeto">Objeto / Serviço Contratado</label>
  <input id="objeto" type="text" name="objeto" value="Prestação de serviços especializados" required>

  <label for="valor">Valor e Condições de Pagamento</label>
  <input id="valor" type="text" name="valor" placeholder="Ex.: R$ 1.500,00 à vista">

  <label for="clausulas">Cláusulas / Observações Adicionais</label>
  <textarea id="clausulas" name="clausulas" rows="7" placeholder="Descreva prazos, condições gerais e observações..."></textarea>

  <button type="submit">Baixar Contrato em PDF</button>
</form>
"""


def render_pagina(aba: str, titulo_pagina: str, miolo: str) -> str:
    return render_template_string(
        ESTILO_BASE,
        aba=aba,
        titulo_pagina=titulo_pagina,
        conteudo=miolo,
    )


def nome_arquivo_seguro(prefixo: str, identificador: str) -> str:
    limpo = re.sub(r"[^A-Za-z0-9_-]+", "_", identificador.strip())[:35].strip("_")
    base = limpo if limpo else prefixo
    return f"{prefixo}_{base}.pdf"


def montar_pdf_linhas(cabecalho: str, subtitulo: str, blocos: list[tuple[str, str]]) -> io.BytesIO:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4
    margem_x = 40
    margem_y = 50
    max_chars = 92

    def nova_pagina():
        c.showPage()
        c.setFont("Helvetica", 11)
        return altura - margem_y

    y = altura - margem_y
    c.setFont("Helvetica-Bold", 15)
    c.drawString(margem_x, y, cabecalho[:90])
    y -= 22

    if subtitulo:
        c.setFont("Helvetica", 10)
        c.drawString(margem_x, y, subtitulo[:105])
        y -= 24

    for rotulo, valor in blocos:
        if y < margem_y + 30:
            y = nova_pagina()
        c.setFont("Helvetica-Bold", 11)
        c.drawString(margem_x, y, f"{rotulo}:")
        y -= 16

        c.setFont("Helvetica", 11)
        linhas_entrada = (valor or "").splitlines() or [""]
        for linha in linhas_entrada:
            texto_restante = linha
            while True:
                if y < margem_y:
                    y = nova_pagina()
                if len(texto_restante) <= max_chars:
                    c.drawString(margem_x, y, texto_restante)
                    y -= 16
                    break
                c.drawString(margem_x, y, texto_restante[:max_chars])
                texto_restante = texto_restante[max_chars:]
                y -= 16

        y -= 10

    c.save()
    buffer.seek(0)
    return buffer


@app.route("/", methods=["GET"])
def inicio():
    hoje = datetime.now().strftime("%d/%m/%Y")
    miolo = render_template_string(FORM_RELATORIOS, data_hoje=hoje)
    return render_pagina("relatorios", "Relatórios - Gerador de PDF", miolo)


@app.route("/relatorios", methods=["GET"])
def pagina_relatorios():
    hoje = datetime.now().strftime("%d/%m/%Y")
    miolo = render_template_string(FORM_RELATORIOS, data_hoje=hoje)
    return render_pagina("relatorios", "Relatórios - Gerador de PDF", miolo)


@app.route("/contratos", methods=["GET"])
def pagina_contratos():
    return render_pagina("contratos", "Contratos - Gerador de PDF", FORM_CONTRATOS)


@app.route("/gerar-relatorio", methods=["POST"])
def gerar_relatorio():
    titulo = request.form.get("titulo", "Relatório").strip()
    referencia = request.form.get("referencia", "").strip()
    descricao = request.form.get("descricao", "").strip()

    subtitulo = f"Referência: {referencia}" if referencia else ""
    pdf_buffer = montar_pdf_linhas(
        cabecalho=titulo,
        subtitulo=subtitulo,
        blocos=[("Descrição", descricao)],
    )
    nome_arq = nome_arquivo_seguro("relatorio", titulo)
    return send_file(
        pdf_buffer,
        as_attachment=True,
        download_name=nome_arq,
        mimetype="application/pdf",
    )


@app.route("/gerar-contrato", methods=["POST"])
def gerar_contrato():
    contratante = request.form.get("contratante", "").strip()
    documento_parte = request.form.get("documento_parte", "").strip()
    objeto = request.form.get("objeto", "").strip()
    valor = request.form.get("valor", "").strip()
    clausulas = request.form.get("clausulas", "").strip()

    hoje = datetime.now().strftime("%d/%m/%Y")
    blocos = [
        ("Contratante", contratante),
        ("CPF / CNPJ", documento_parte or "Não informado"),
        ("Objeto", objeto),
        ("Valor e Pagamento", valor or "Conforme acordado"),
        ("Cláusulas e Observações", clausulas or "Sem observações adicionais."),
    ]
    pdf_buffer = montar_pdf_linhas(
        cabecalho="CONTRATO DE PRESTAÇÃO DE SERVIÇOS",
        subtitulo=f"Emitido em: {hoje}",
        blocos=blocos,
    )
    nome_arq = nome_arquivo_seguro("contrato", contratante)
    return send_file(
        pdf_buffer,
        as_attachment=True,
        download_name=nome_arq,
        mimetype="application/pdf",
    )


if __name__ == "__main__":
    porta = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=porta)
