from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from functools import wraps
import hashlib
import hmac
import html as html_lib
import io
import json
import math
import os
import re
import secrets
import shutil
import threading
import unicodedata
import urllib.parse
from zoneinfo import ZoneInfo

from flask import (
    Flask,
    make_response,
    redirect,
    render_template_string,
    request,
    send_file,
    url_for,
)
from PIL import Image as PILImage, ImageOps
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    requests = None
    HAS_REQUESTS = False

try:
    from google import genai
    from google.genai import types
    HAS_GEMINI = True
except ImportError:
    genai = None
    types = None
    HAS_GEMINI = False

app = Flask(__name__)

TZ_BRASILIA = ZoneInfo("America/Sao_Paulo")


def agora_br() -> datetime:
    return datetime.now(TZ_BRASILIA).replace(tzinfo=None)


PASTA_BASE = os.path.dirname(os.path.abspath(__file__))
PASTA_DADOS = os.environ.get("AIC_DATA_DIR", os.path.join(PASTA_BASE, "data"))
PASTA_CLIENTES = os.path.join(PASTA_DADOS, "clientes")
ARQUIVO_ESTADO = os.path.join(PASTA_DADOS, "estado_unificado.json")
ARQUIVO_CONTATOS_SP = os.path.join(PASTA_DADOS, "contatos_sp_investigacao.json")
ARQUIVO_DIRETORIO_CONTATOS = os.path.join(PASTA_DADOS, "diretorio_contatos_aic.json")
CAMINHO_LOGO = os.path.join(PASTA_BASE, "logo-aic.jpg")

BASE_LAT = -22.6940472
BASE_LON = -47.6552268
ORIGEM_ORCAMENTO_LABEL = "Piracicaba - SP"
PRAZO_PADRAO_CASO = "20 dias corridos"

CONSUMO_VEICULO_KM_L = Decimal("9.1")
PRECO_COMBUSTIVEL_PADRAO = Decimal("6.09")
VALOR_HORA_SP = Decimal("100.00")
VALOR_HORA_FORA_SP = Decimal("200.00")

VALOR_HORA_COMPORTAMENTAL_PIRACICABA = Decimal("120.00")
VALOR_HORA_COMPORTAMENTAL_FORA_PIRACICABA_SP = Decimal("160.00")
VALOR_HORA_COMPORTAMENTAL_FORA_SP = Decimal("220.00")

VALOR_HORA_PARADEIRO_PIRACICABA = Decimal("200.00")
VALOR_HORA_PARADEIRO_FORA_PIRACICABA_SP = Decimal("300.00")
VALOR_HORA_PARADEIRO_FORA_SP = Decimal("500.00")

HORAS_POR_DIA_CAMPO = Decimal("8.0")
GATILHO_DISTANCIA_HOTEL_KM = Decimal("100.00")
VALOR_DIARIA_HOTEL = Decimal("160.00")
PERICULOSIDADE_PIRACICABA_DIA = Decimal("50.00")
PERICULOSIDADE_OUTRA_CIDADE_DIA = Decimal("100.00")
ALMOCO_DIA = Decimal("45.00")

TELEFONE_CONTATO_DIGITOS = "19990256320"
WHATSAPP_AIC_URL = f"https://wa.me/55{TELEFONE_CONTATO_DIGITOS}"

MEUS_NUMEROS_IGNORAR = {
    f"55{re.sub(r'\\D', '', TELEFONE_CONTATO_DIGITOS)}",
    "5519989317739",
}

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GOOGLE_CSE_API_KEY = os.environ.get("GOOGLE_CSE_API_KEY", "").strip()
GOOGLE_CSE_CX = os.environ.get("GOOGLE_CSE_CX", "").strip()
SERPER_API_KEY = os.environ.get("SERPER_API_KEY", "").strip()

CHAVE_PIX_PAGAMENTO = "+5519989317739"
RECEBEDOR_PIX_NOME = "ROBERT MOISES EDUARDO DA SILVA"
RECEBEDOR_PIX_CIDADE = "PIRACICABA"

USUARIO_ADMIN = os.environ.get("AIC_USER", "charliesp")
SENHA_ADMIN = os.environ.get("AIC_PASS", "102030")
CHAVE_SESSAO = os.environ.get("AIC_SECRET_KEY", "aic-chave-fixa-sessao-2026").encode("utf-8")
app.secret_key = CHAVE_SESSAO.decode("utf-8")
NOME_COOKIE_ADMIN = "aic_admin_sessao"

ESTADO_LOCK = threading.Lock()
CACHE_ROTAS: dict[str, dict] = {}
CACHE_PROSPECCAO: dict[str, list[dict]] = {}

DDDS_SAO_PAULO = {"11", "12", "13", "14", "15", "16", "17", "18", "19"}

DIRETORIO_PDF_INICIAL: list[dict] = [
    # 1. Escritórios de Advocacia (41)
    {"segmento": "1. Escritórios de Advocacia", "nome": "Advocacia Godoy", "cidade": "Piracicaba - SP", "endereco": "R. Moraes Barros, 956 - Centro", "telefone": "(19) 3433-7202", "whatsapp_status": "Sim — (19) 3433-7202", "whatsapp_num": "(19) 3433-7202", "canal": "advocaciagodoy.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Advocacia Ávila - Dr. Cristiano Ávila", "cidade": "Piracicaba - SP", "endereco": "R. Prudente de Morais, 459 - 2º Andar - Centro", "telefone": "(11) 98519-3150", "whatsapp_status": "Sim — (11) 98519-3150", "whatsapp_num": "(11) 98519-3150", "canal": "advocaciaavila.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Mariane Marçal de Araujo Advocacia", "cidade": "Piracicaba - SP", "endereco": "R. João Oliveira Algodoal, 12 - Sl 4 - Jd. Elite", "telefone": "(19) 99641-6741", "whatsapp_status": "Sim — (19) 99641-6741", "whatsapp_num": "(19) 99641-6741", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Jamil Aparecido Milani Advogados", "cidade": "Piracicaba - SP", "endereco": "R. Treze de Maio, 797 - Sl 11 - Centro", "telefone": "(19) 3435-7552", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3435-7552", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "FP Advocacia Trabalhista", "cidade": "Piracicaba - SP", "endereco": "Av. Dois Córregos, 1000 - Piracicamirim", "telefone": "(19) 98355-5007", "whatsapp_status": "Sim — (19) 98355-5007", "whatsapp_num": "5519983555007", "canal": "wa.me/5519983555007"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Karoline Correia Carreira Advocacia", "cidade": "Piracicaba - SP", "endereco": "R. Voluntários de Piracicaba, 1105 - Sl 2 - Cidade Alta", "telefone": "(19) 98955-4747", "whatsapp_status": "Sim — (19) 98955-4747", "whatsapp_num": "(19) 98955-4747", "canal": "advkaroline correia.vercel.app"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Sabino Advogados - Família e Sucessões", "cidade": "Piracicaba - SP", "endereco": "R. Gov. Pedro de Toledo, 1412 - Centro", "telefone": "(19) 97419-1111", "whatsapp_status": "Sim — (19) 97419-1111", "whatsapp_num": "(19) 97419-1111", "canal": "instagram.com/yasminsabino.adv"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Janaina Leite Advocacia", "cidade": "Piracicaba - SP", "endereco": "Av. Dona Francisca, 499 - Sl 8 - Vila Rezende", "telefone": "(19) 99966-1778", "whatsapp_status": "Sim — (19) 99966-1778", "whatsapp_num": "(19) 99966-1778", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Luana Alexandre Bomtempo Advocacia", "cidade": "Piracicaba - SP", "endereco": "R. Campos Salles, 1818 - S 62 - Vila Boyes", "telefone": "(19) 98814-8452", "whatsapp_status": "Sim — (19) 98814-8452", "whatsapp_num": "(19) 98814-8452", "canal": "instagram.com/adv.luanabomtempo"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Dra. Ellen Sgarbiero Advocacia", "cidade": "Piracicaba - SP", "endereco": "R. Rafael Aloisi - Piracicaba", "telefone": "(19) 98102-9844", "whatsapp_status": "Sim — (19) 98102-9844", "whatsapp_num": "(19) 98102-9844", "canal": "ellensgarbiero.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Emerson Maximo Advocacia", "cidade": "Piracicaba - SP", "endereco": "Av. Dr. João Teodoro, 1498 - Vila Rezende", "telefone": "(19) 99608-0983", "whatsapp_status": "Sim — (19) 99608-0983", "whatsapp_num": "(19) 99608-0983", "canal": "maximoadvogado.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Manfrinato e Queiroz Advocacia", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "Via Site Oficial", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "manfrinatoequeirozadv.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Seghese Advocacia", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "Via Site Oficial", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "segheseadvocacia.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "RH Advogados", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "Via Site Oficial", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "rhadvogados.adv.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Pollo, Oliveira & Quiles Advogados", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "Via Site Oficial", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "poq.adv.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Dr. Silas Gonçalves Mariano", "cidade": "Piracicaba - SP", "endereco": "R. Saldanha Marinho, 1933 - Centro", "telefone": "(19) 3434-8854", "whatsapp_status": "Não (SMS / Telefone)", "whatsapp_num": "", "canal": "advogadosmariano.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Vicenzotto Advogados", "cidade": "Piracicaba - SP", "endereco": "R. Treze de Maio, 797 - Sl 15 - Centro", "telefone": "(19) 3434-0000", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "BMV Advogados (Barrichello, Masson e Venâncio)", "cidade": "Piracicaba - SP", "endereco": "R. Santa Cruz, 674 - Alto", "telefone": "Via Google Maps", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Gonzaga Franco Advogados", "cidade": "Piracicaba - SP", "endereco": "R. Quinze de Novembro, 631 - Centro", "telefone": "Via Google Maps", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Pedroso Advogados Associados", "cidade": "Piracicaba - SP", "endereco": "Av. Brasil, 1000 - Cidade Jardim", "telefone": "Via Google Maps", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Marques e Marques Advogados", "cidade": "Piracicaba - SP", "endereco": "R. Dr. João Sampaio, 899 - São Judas", "telefone": "(19) 3422-7045", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "marquesadvogados.com"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "ALARICO ADVOGADOS", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "Av. Monte Castelo, 343 - Centro", "telefone": "(19) 3628-1110", "whatsapp_status": "Sim — (19) 99726-7890", "whatsapp_num": "(19) 99726-7890", "canal": "alaricoadvogados.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Pereira Marangoni Advogados", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "R. Santa Bárbara, 729 - Sl 42 - Centro", "telefone": "(19) 99364-9440", "whatsapp_status": "Sim — (19) 99364-9440", "whatsapp_num": "(19) 99364-9440", "canal": "Google Sites"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Carine Santana | Advogada", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "R. José Fernandes Mollon, 322 - Sl 4", "telefone": "(19) 99361-3813", "whatsapp_status": "Sim — (19) 99361-3813", "whatsapp_num": "(19) 99361-3813", "canal": "carinesantana.com"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Kamila Victório Advocacia", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "R. Prof. Antônio Arruda Ribeiro, 85", "telefone": "(19) 98981-0323", "whatsapp_status": "Sim — (19) 98981-0323", "whatsapp_num": "(19) 98981-0323", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Advocacia Jaqueline Ferreira", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "Av. Alfredo Contato, 615 - Sl 01", "telefone": "(19) 98147-9956", "whatsapp_status": "Sim — (19) 98147-9956", "whatsapp_num": "(19) 98147-9956", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Dutra Advogados (Dra. Claudia Dutra)", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "Atendimento Regional SBO / Americana", "telefone": "(19) 99225-3854", "whatsapp_status": "Sim — (19) 99225-3854", "whatsapp_num": "(19) 99225-3854", "canal": "advogadosdutra.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Dra. Jaíra Roberta Azevedo Carvalho", "cidade": "Americana - SP", "endereco": "R. Princesa Isabel, 120 - Centro", "telefone": "(19) 98164-6949", "whatsapp_status": "Sim — (19) 98164-6949", "whatsapp_num": "(19) 98164-6949", "canal": "Google Maps"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Galassi e Nazatto Advogados", "cidade": "Americana - SP", "endereco": "R. Luís Delbem, 52 - Sl 03 - Vila Pavan", "telefone": "(19) 3601-1773", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3601-1773", "canal": "galassienazatto.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Simone Rossi - Advogada Trabalhista", "cidade": "Americana - SP", "endereco": "R. Carioba, 20 - Centro", "telefone": "(19) 99734-0790", "whatsapp_status": "Não (SMS / Telefone)", "whatsapp_num": "", "canal": "simonerossi.adv.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Ângela Morgana Advocacia", "cidade": "Limeira - SP", "endereco": "R. Emílio Kuntz Busch, 527 - Anavec", "telefone": "(19) 99740-7201", "whatsapp_status": "Sim — (19) 99740-7201", "whatsapp_num": "(19) 99740-7201", "canal": "angelamorganaadvocacia.com"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Castiglioni e Santos Advogados Associados", "cidade": "Limeira - SP", "endereco": "R. Treze de Maio, 257 - Centro", "telefone": "(19) 3441-7111", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3441-7111", "canal": "castiglioniesantos.adv.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Menezes Bonato Advogados", "cidade": "Limeira - SP", "endereco": "R. Sete de Setembro, 602 - Centro", "telefone": "(19) 3444-8624", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3444-8624", "canal": "menezesbonato.adv.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Dra. Raabe Ariza (Ariza & Amaral)", "cidade": "Limeira - SP", "endereco": "Limeira - SP", "telefone": "(19) 99913-0437", "whatsapp_status": "Sim — (19) 99913-0437", "whatsapp_num": "(19) 99913-0437", "canal": "b12sites.com"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Rafael Pires Advocacia", "cidade": "Rio Claro - SP", "endereco": "Av. 1, 511 - Centro", "telefone": "(19) 99624-7676", "whatsapp_status": "Sim — (19) 99624-7676", "whatsapp_num": "5519996247676", "canal": "wa.me/5519996247676"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Caroline Filier Beloto Advocacia", "cidade": "Rio Claro - SP", "endereco": "Av. 9, 625 - Saúde", "telefone": "(19) 98226-9181", "whatsapp_status": "Sim — (19) 98226-9181", "whatsapp_num": "(19) 98226-9181", "canal": "carolinebeloto.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Dra. Amanda Gaino Franco Bregadioli", "cidade": "Rio Claro - SP", "endereco": "R. 8, 1035 - Centro", "telefone": "(19) 98128-4300", "whatsapp_status": "Sim — (19) 98128-4300", "whatsapp_num": "(19) 98128-4300", "canal": "escritorio-online.com"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Advocacia Maschietto (Dr. Clovis Maschietto)", "cidade": "Capivari - SP", "endereco": "R. Cel. Delfino, 134 - Centro", "telefone": "(19) 98136-9460", "whatsapp_status": "Sim — (19) 98136-9460", "whatsapp_num": "(19) 98136-9460", "canal": "clovismaschietto.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Dr. Juliano Lacerda Advocacia", "cidade": "Capivari - SP", "endereco": "R. André de Melo, 286 - Centro", "telefone": "(19) 98958-8576", "whatsapp_status": "Sim — (19) 98958-8576", "whatsapp_num": "(19) 98958-8576", "canal": "lacerdaadvocacia.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Advocacia Pereira", "cidade": "Capivari - SP", "endereco": "R. João Vaz, 681 - Centro", "telefone": "(19) 99343-6566", "whatsapp_status": "Sim — (19) 99343-6566", "whatsapp_num": "(19) 99343-6566", "canal": "advocaciapereirasp.com.br"},
    {"segmento": "1. Escritórios de Advocacia", "nome": "Milena Carvalho Advocacia", "cidade": "Capivari - SP", "endereco": "Av. Piratininga, 508 - Sl 04 - Vila Souza", "telefone": "(19) 98919-7138", "whatsapp_status": "Sim — (19) 98919-7138", "whatsapp_num": "(19) 98919-7138", "canal": "Instagram"},

    # 2. Logística, Transportadoras e Centros de Distribuição (29)
    {"segmento": "2. Logística e Transportadoras", "nome": "Fernando Express Transportadora", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "(19) 99700-5176", "whatsapp_status": "Sim — (19) 99700-5176", "whatsapp_num": "(19) 99700-5176", "canal": "fernandoexpress.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "CIA Cargas Transportes e Logística", "cidade": "Piracicaba - SP", "endereco": "R. Paulo Luiz Colognese, 190 - Santa Rosa", "telefone": "(19) 99721-7595", "whatsapp_status": "Sim — (19) 99721-7595", "whatsapp_num": "(19) 99721-7595", "canal": "ciacargas.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Marije Logística e Transportes", "cidade": "Piracicaba - SP", "endereco": "R. José Pinto de Almeida, 149 - Sl 05", "telefone": "(19) 3421-5351", "whatsapp_status": "Sim — (19) 99212-5551", "whatsapp_num": "(19) 99212-5551", "canal": "marije.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Move Express – Fretes e Logística", "cidade": "Piracicaba - SP", "endereco": "Av. Dr. Paulo de Moraes, 555 - Centro", "telefone": "(19) 99234-9565", "whatsapp_status": "Sim — (19) 99234-9565", "whatsapp_num": "(19) 99234-9565", "canal": "moveentregas.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Queiroz Transportes", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "(19) 99493-2413", "whatsapp_status": "Sim — (19) 99493-2413", "whatsapp_num": "(19) 99493-2413", "canal": "Google Maps"},
    {"segmento": "2. Logística e Transportadoras", "nome": "TransD Transportes", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "(19) 3422-0648", "whatsapp_status": "Sim — (19) 99728-8637", "whatsapp_num": "(19) 99728-8637", "canal": "piracicabafacil.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Barela Transportes", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "(19) 99698-8630", "whatsapp_status": "Sim — (19) 99698-8630", "whatsapp_num": "(19) 99698-8630", "canal": "piracicabafacil.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "CPA Express Logística", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "Via Site Oficial", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "cpaexpress.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Courier Express Logística", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "Via Site / WhatsApp", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "courierexpress.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "STEEL LOG Piracicaba", "cidade": "Piracicaba - SP", "endereco": "Rod. SP-127, Km 26 - Pq. São Jorge", "telefone": "(19) 3185-0441", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "steellog.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "STE Transportes S.A.", "cidade": "Piracicaba - SP", "endereco": "R. Luiz Silveira Pedreira, 100 - Capim Fino", "telefone": "(19) 3052-8300", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "stetransportes.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Novamérica Transportes", "cidade": "Piracicaba - SP", "endereco": "R. Alexandre Herculano, 120 - Vila Monteiro", "telefone": "(19) 3422-2556", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "novamericatransportes.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Piralog Logística", "cidade": "Piracicaba - SP", "endereco": "R. Frei Honório Franco, 90 - Jd. Abaeté", "telefone": "Via Site Oficial", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "piralog.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Glovis Brasil Logística Ltda.", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "(19) 3430-5467", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "ANTT / HiperTMS"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Luzardi Transportes Ltda.", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "R. do Café, 676 - Jardim Pérola", "telefone": "(19) 3457-1067", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3457-1067", "canal": "luzardi.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "AMR Cargas e Encomendas Ltda.", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "R. do Aço, 378 - Jardim Pérola", "telefone": "(19) 3458-2202", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3458-2202", "canal": "amrcargas.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "AG Logística e Transportes", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "R. Maria Isabel Sans Dodson, 110", "telefone": "(19) 99866-7873", "whatsapp_status": "Sim — (19) 99866-7873", "whatsapp_num": "(19) 99866-7873", "canal": "agtransporteslog.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Vetlog Transportadora", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "Av. Claudionor Furlan, 333 - CINTEC", "telefone": "(19) 99425-0065", "whatsapp_status": "Sim — (19) 99425-0065", "whatsapp_num": "(19) 99425-0065", "canal": "Google Maps"},
    {"segmento": "2. Logística e Transportadoras", "nome": "D. Aquino Transportadora", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "R. Alfeu Schmidt, 260 - Planalto do Sol II", "telefone": "(19) 2216-9919", "whatsapp_status": "Sim — (19) 98221-6111", "whatsapp_num": "(19) 98221-6111", "canal": "daquinotransportes.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "JadLog Americana (TWA Logística)", "cidade": "Americana - SP", "endereco": "Av. de Cillo, 4021 - Jardim São José", "telefone": "(19) 3012-2404", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3012-2404", "canal": "twalogistica.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "MFT Express Transportes", "cidade": "Americana - SP", "endereco": "Av. São Jerônimo, 2449 - Morada do Sol", "telefone": "(19) 3604-4446", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3604-4446", "canal": "mftexpress.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "SSALOG Transporte e Logística", "cidade": "Americana - SP", "endereco": "R. Pres. Vargas, 925 - Vila Pavan", "telefone": "(19) 98191-5596", "whatsapp_status": "Sim — (19) 98191-5596", "whatsapp_num": "(19) 98191-5596", "canal": "ssalogistica.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Novorumo Transportes Ltda.", "cidade": "Limeira - SP", "endereco": "Via Anhanguera, Km 141 - Bairro dos Pires", "telefone": "(19) 3513-9100", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3513-9100", "canal": "novorumotrans.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Covre Transportes e Logística", "cidade": "Limeira - SP", "endereco": "Via Anhanguera, Km 147,5 - Jd. Nova Limeira", "telefone": "(19) 3404-4688", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3404-4688", "canal": "covre.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "JadLog Limeira (RMC Logística)", "cidade": "Limeira - SP", "endereco": "R. José Malaman, 77 - Granja Machado", "telefone": "(19) 98320-0692", "whatsapp_status": "Sim — (19) 98320-0692", "whatsapp_num": "(19) 98320-0692", "canal": "jadlogrmc.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Transportadora Spego", "cidade": "Rio Claro - SP", "endereco": "R. 4 Ji, 166 - Jardim Inocoop", "telefone": "(19) 99927-3877", "whatsapp_status": "Sim — (19) 99927-3877", "whatsapp_num": "(19) 99927-3877", "canal": "Google Maps"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Centro Logístico de Rio Claro", "cidade": "Rio Claro - SP", "endereco": "Av. Cabo Basílio Zechim Jr, 344", "telefone": "(19) 3523-8003", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "centrologisticorioclaro.com.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Capivari Soluções Logísticas", "cidade": "Capivari - SP", "endereco": "Eixo SP-075 / Capivari - SP", "telefone": "(19) 3765-8700", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3765-8700", "canal": "capivari.log.br"},
    {"segmento": "2. Logística e Transportadoras", "nome": "Transportadora Equipartis Express", "cidade": "Capivari - SP", "endereco": "R. Alcides Pires de Campos, 334", "telefone": "(19) 3492-1000", "whatsapp_status": "Não (Messenger / Tel)", "whatsapp_num": "", "canal": "equipartis.com.br"},

    # 3. Segurança Privada, Vigilância e Prevenção de Perdas (14)
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Gear Segurança", "cidade": "Piracicaba / Limeira - SP", "endereco": "Atendimento Regional - Piracicaba", "telefone": "Via Site / WhatsApp", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "gearseguranca.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Grupo Miner Segurança", "cidade": "Piracicaba / Limeira - SP", "endereco": "Atendimento Regional - Piracicaba", "telefone": "Via Site / WhatsApp", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "grupominer.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Versátil Serviços e Terceirização", "cidade": "Piracicaba - SP", "endereco": "R. São João, 804 - Cidade Alta", "telefone": "(19) 2533-1323", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 2533-1323", "canal": "versatilpiracicaba.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "BM Segurança Patrimonial", "cidade": "Piracicaba - SP", "endereco": "Piracicaba e Região - SP", "telefone": "(14) 99840-3186", "whatsapp_status": "Sim — (14) 99840-3186", "whatsapp_num": "(14) 99840-3186", "canal": "gamma.site"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Meip Monitoramento Ltda.", "cidade": "Piracicaba - SP", "endereco": "Av. Dr. Paulo de Morais, 555 - Sl 12", "telefone": "(19) 99931-8847", "whatsapp_status": "Sim — (19) 99931-8847", "whatsapp_num": "(19) 99931-8847", "canal": "meip.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Lucci Alarmes", "cidade": "Piracicaba - SP", "endereco": "R. Dona Eugênia, 373 - Centro", "telefone": "(19) 3428-1213", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3428-1213", "canal": "luccialarmes.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "PiraSeg Tecnologia e Segurança", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "Via Site Oficial", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "piraseg.com"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Spartaco Terceirizações Ltda.", "cidade": "Piracicaba - SP", "endereco": "Piracicaba - SP", "telefone": "Via Site Oficial", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "spartaco.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Proteja Segurança", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "R. Graça Martins, 138 - Centro", "telefone": "(19) 3455-0707", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "(19) 3455-0707", "canal": "protejaseg.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "SOS Segurança Inteligente", "cidade": "Americana - SP", "endereco": "R. Dom Pedro II, 878 - Vila Galo", "telefone": "(19) 3471-4516", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3471-4516", "canal": "sosseguranca.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "PS Proteção – Proteção e Segurança", "cidade": "Americana / SBO - SP", "endereco": "R. São Gabriel, 1623 - Vila Belvedere", "telefone": "(19) 3478-7799", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3478-7799", "canal": "psprotecao.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Segserve Segurança Privada", "cidade": "Limeira - SP", "endereco": "R. Benedicto de Paula, 293 - Jd. Lago Azul", "telefone": "(19) 99637-7143", "whatsapp_status": "Sim — (19) 99637-7143", "whatsapp_num": "(19) 99637-7143", "canal": "segserveseguranca.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Grupo Semprel – Segurança e Facilities", "cidade": "Rio Claro - SP", "endereco": "Av. M 27, 32 - Jardim Floridiana", "telefone": "(19) 3535-4711", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3535-4711", "canal": "gruposemprel.com.br"},
    {"segmento": "3. Segurança Privada e Vigilância", "nome": "Persegue Segurança", "cidade": "Capivari - SP", "endereco": "Base Operacional Capivari - SP", "telefone": "Via Site / WhatsApp", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "", "canal": "persegueseguranca.com.br"},

    # 4. Indústrias (12)
    {"segmento": "4. Indústrias", "nome": "Caterpillar Brasil Ltda.", "cidade": "Piracicaba - SP", "endereco": "Rod. SP-304, Km 157 - Dist. Ind. Unileste", "telefone": "(19) 2106-2106", "whatsapp_status": "Não (Corporativo)", "whatsapp_num": "", "canal": "caterpillar.com"},
    {"segmento": "4. Indústrias", "nome": "Hyundai Motor Brasil (HMB)", "cidade": "Piracicaba - SP", "endereco": "Av. Hyundai, 777 - Água Santa", "telefone": "0800 770 3355", "whatsapp_status": "Sim — (11) 99794-3355", "whatsapp_num": "(11) 99794-3355", "canal": "hyundai.com.br"},
    {"segmento": "4. Indústrias", "nome": "ArcelorMittal Brasil", "cidade": "Piracicaba - SP", "endereco": "Av. Mal. Castelo Branco, 101 - Jd. Primavera", "telefone": "(19) 3403-6500", "whatsapp_status": "Não (Corporativo)", "whatsapp_num": "", "canal": "brasil.arcelormittal.com"},
    {"segmento": "4. Indústrias", "nome": "Dedini S/A Indústrias de Base", "cidade": "Piracicaba - SP", "endereco": "Rod. SP-127, Km 26,3 - Vila Rezende", "telefone": "(19) 3403-3000", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "dedini.com.br"},
    {"segmento": "4. Indústrias", "nome": "Oji Papéis Especiais Ltda.", "cidade": "Piracicaba - SP", "endereco": "Av. Dr. João Teodoro, 1900 - Vila Rezende", "telefone": "(19) 3403-7000", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "ojipapeis.com.br"},
    {"segmento": "4. Indústrias", "nome": "NG Metalúrgica S.A.", "cidade": "Piracicaba - SP", "endereco": "Est. Lázaro Pedro de Oliveira, 300 - Capim Fino", "telefone": "(19) 3429-7272", "whatsapp_status": "Sim — Botão no site", "whatsapp_num": "(19) 3429-7272", "canal": "ngmetalurgica.com.br"},
    {"segmento": "4. Indústrias", "nome": "Metalpira Metalúrgica", "cidade": "Piracicaba - SP", "endereco": "Av. São Paulo, 2166 - Pauliceia", "telefone": "(19) 2534-0021", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "metalpira.com.br"},
    {"segmento": "4. Indústrias", "nome": "Usilev Indústria e Usinagem", "cidade": "Piracicaba - SP", "endereco": "R. Fausto Lex, 191 - Jardim Pacaembu", "telefone": "(19) 3433-9719", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3433-9719", "canal": "usilev.com.br"},
    {"segmento": "4. Indústrias", "nome": "Indústrias Romi S.A.", "cidade": "Santa Bárbara d'Oeste - SP", "endereco": "Av. Pérola Byington, 56 - Centro", "telefone": "(19) 3455-9000", "whatsapp_status": "Não (Corporativo)", "whatsapp_num": "", "canal": "romi.com"},
    {"segmento": "4. Indústrias", "nome": "Goodyear do Brasil", "cidade": "Americana - SP", "endereco": "Av. dos Pinheiros, s/n - Pq. Novo Mundo", "telefone": "(19) 3471-8000", "whatsapp_status": "Não (Corporativo)", "whatsapp_num": "", "canal": "goodyear.com.br"},
    {"segmento": "4. Indústrias", "nome": "Ajinomoto do Brasil", "cidade": "Limeira - SP", "endereco": "Via Anhanguera, Km 131 - Jaguari", "telefone": "(19) 3404-9000", "whatsapp_status": "Não (Corporativo)", "whatsapp_num": "", "canal": "ajinomoto.com.br"},
    {"segmento": "4. Indústrias", "nome": "Whirlpool S.A.", "cidade": "Rio Claro - SP", "endereco": "Av. Brasil, 4000 - Distrito Industrial", "telefone": "(19) 3522-5000", "whatsapp_status": "Não (Corporativo)", "whatsapp_num": "", "canal": "whirlpool.com.br"},

    # 5. Agronegócio, Usinas Sucroenergéticas e Cooperativas (6)
    {"segmento": "5. Agronegócio e Usinas", "nome": "Raízen — Bioparque Costa Pinto", "cidade": "Piracicaba - SP", "endereco": "Rod. SP-308, Km 175 - Santa Teresinha", "telefone": "(19) 3403-2000", "whatsapp_status": "Não (Corporativo)", "whatsapp_num": "", "canal": "raizen.com.br"},
    {"segmento": "5. Agronegócio e Usinas", "nome": "CTC — Centro de Tecnologia Canavieira", "cidade": "Piracicaba - SP", "endereco": "Fazenda Santo Antônio, s/n", "telefone": "(19) 3429-8199", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "ctc.com.br"},
    {"segmento": "5. Agronegócio e Usinas", "nome": "Usina Alto Alegre S/A", "cidade": "Piracicaba - SP", "endereco": "R. Treze de Maio, 797 - Centro", "telefone": "(19) 3434-3968", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "usinaaltoalegre.com.br"},
    {"segmento": "5. Agronegócio e Usinas", "nome": "Coplacana (Cooperativa)", "cidade": "Piracicaba - SP", "endereco": "Av. Com. Luciano Guidotti, 1937", "telefone": "(19) 3401-2200", "whatsapp_status": "Sim — Canal Cooperado", "whatsapp_num": "(19) 3401-2200", "canal": "coplacana.com.br"},
    {"segmento": "5. Agronegócio e Usinas", "nome": "Usina São Martinho (Unidade Iracema)", "cidade": "Iracemápolis - SP", "endereco": "Fazenda Iracema, s/n - Zona Rural", "telefone": "(19) 3456-9000", "whatsapp_status": "Não (Corporativo)", "whatsapp_num": "", "canal": "saomartinho.com.br"},
    {"segmento": "5. Agronegócio e Usinas", "nome": "Usina São José (Zilor)", "cidade": "Rio das Pedras - SP", "endereco": "Fazenda São José, s/n - Zona Rural", "telefone": "(19) 3493-9000", "whatsapp_status": "Não informado", "whatsapp_num": "", "canal": "zilor.com.br"},

    # 6. Varejo, Supermercados e Redes Atacadistas (8)
    {"segmento": "6. Varejo, Supermercados e Atacado", "nome": "Supermercados Pague Menos", "cidade": "SBO / Piracicaba - SP", "endereco": "Av. Santa Bárbara, 777 - Vila Mollon", "telefone": "(19) 3499-1000", "whatsapp_status": "Sim — Canal Oficial", "whatsapp_num": "(19) 3499-1000", "canal": "superpaguemenos.com.br"},
    {"segmento": "6. Varejo, Supermercados e Atacado", "nome": "Atacadão — Piracicaba Piracicamirim", "cidade": "Piracicaba - SP", "endereco": "Av. Dr. Cássio Pascoal Padovani, 150", "telefone": "(19) 3372-6169", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 3372-6169", "canal": "atacadao.com.br"},
    {"segmento": "6. Varejo, Supermercados e Atacado", "nome": "Arena Atacado — Vila Industrial", "cidade": "Piracicaba - SP", "endereco": "Av. Brasília, 571 - Vila Industrial", "telefone": "(19) 99712-2152", "whatsapp_status": "Sim — (19) 99712-2152", "whatsapp_num": "(19) 99712-2152", "canal": "arenaatacado.com.br"},
    {"segmento": "6. Varejo, Supermercados e Atacado", "nome": "Max Atacadista (Grupo Muffato)", "cidade": "Piracicaba - SP", "endereco": "Av. Dois Córregos, 3005", "telefone": "(19) 3052-7846", "whatsapp_status": "Não (Messenger / SAC)", "whatsapp_num": "", "canal": "maxatacadista.com.br"},
    {"segmento": "6. Varejo, Supermercados e Atacado", "nome": "Atacadinho Piracicaba", "cidade": "Piracicaba - SP", "endereco": "Av. Me. Maria Teodora, 83 - Jaraguá", "telefone": "(19) 99807-7335", "whatsapp_status": "Sim — (19) 99807-7335", "whatsapp_num": "(19) 99807-7335", "canal": "Google Maps"},
    {"segmento": "6. Varejo, Supermercados e Atacado", "nome": "Covabra Supermercados", "cidade": "Piracicaba / Limeira - SP", "endereco": "Av. Independência, 2757 - Alemães", "telefone": "(19) 3403-4800", "whatsapp_status": "Sim — Canal Oficial", "whatsapp_num": "(19) 3403-4800", "canal": "covabra.com.br"},
    {"segmento": "6. Varejo, Supermercados e Atacado", "nome": "Delta Supermercados", "cidade": "Piracicaba - SP", "endereco": "Av. Dr. Paulo de Moraes, 1001 - Paulista", "telefone": "(19) 3437-7700", "whatsapp_status": "Sim — Canal Oficial", "whatsapp_num": "(19) 3437-7700", "canal": "deltasuper.com.br"},
    {"segmento": "6. Varejo, Supermercados e Atacado", "nome": "Enxuto Supermercados", "cidade": "Piracicaba / Rio Claro - SP", "endereco": "Av. Armando de Salles Oliveira, 1600", "telefone": "(19) 3417-8900", "whatsapp_status": "Sim — Canal Oficial", "whatsapp_num": "(19) 3417-8900", "canal": "enxuto.com.br"},

    # 7. Construtoras, Incorporadoras e Engenharia (6)
    {"segmento": "7. Construtoras e Engenharia", "nome": "Stilus Construtora e Incorporadora", "cidade": "Piracicaba - SP", "endereco": "Av. Estados Unidos, 960 - Cidade Jardim", "telefone": "(19) 2534-8888", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 2534-8888", "canal": "construtorastilus.com.br"},
    {"segmento": "7. Construtoras e Engenharia", "nome": "SCA Construtora", "cidade": "Piracicaba - SP", "endereco": "R. Voluntários de Piracicaba, 367 - Sl 3", "telefone": "(19) 99747-6891", "whatsapp_status": "Sim — (19) 99747-6891", "whatsapp_num": "(19) 99747-6891", "canal": "scaconstrutora.com.br"},
    {"segmento": "7. Construtoras e Engenharia", "nome": "Le Mans Construtora", "cidade": "Piracicaba - SP", "endereco": "R. Manoel Ferraz de Arruda Campos, 463", "telefone": "(19) 2533-0370", "whatsapp_status": "Sim — Google Maps", "whatsapp_num": "(19) 2533-0370", "canal": "lemansconstrutora.com.br"},
    {"segmento": "7. Construtoras e Engenharia", "nome": "Construtora Gomes", "cidade": "Piracicaba - SP", "endereco": "Centro, Piracicaba - SP", "telefone": "(19) 98156-6205", "whatsapp_status": "Sim — (19) 98156-6205", "whatsapp_num": "(19) 98156-6205", "canal": "construtoragomes.store"},
    {"segmento": "7. Construtoras e Engenharia", "nome": "Embraplan Engenharia e Construções", "cidade": "Piracicaba - SP", "endereco": "Av. Carlos Botelho, 600 - São Dimas", "telefone": "(19) 3437-5000", "whatsapp_status": "Sim — Canal Comercial", "whatsapp_num": "(19) 3437-5000", "canal": "embraplan.com.br"},
    {"segmento": "7. Construtoras e Engenharia", "nome": "Frias Neto Consultoria / Incorporações", "cidade": "Piracicaba - SP", "endereco": "R. Boa Morte, 1600 - Centro", "telefone": "(19) 3372-5000", "whatsapp_status": "Sim — Canal Oficial", "whatsapp_num": "(19) 3372-5000", "canal": "friasneto.com.br"},

    # 8. Seguradoras, Saúde e Instituições Financeiras (6)
    {"segmento": "8. Seguradoras, Saúde e Finanças", "nome": "Unimed Piracicaba (Hospital e Operadora)", "cidade": "Piracicaba - SP", "endereco": "Av. Antônio Correa Barbosa, 1680", "telefone": "(19) 3436-8000", "whatsapp_status": "Sim — Canal Oficial", "whatsapp_num": "(19) 3436-8000", "canal": "unimedpiracicaba.com.br"},
    {"segmento": "8. Seguradoras, Saúde e Finanças", "nome": "Hospital dos Fornecedores de Cana (HFC)", "cidade": "Piracicaba - SP", "endereco": "Av. Barão de Valença, 716 - Vila Rezende", "telefone": "(19) 3403-2800", "whatsapp_status": "Sim — Canal Oficial", "whatsapp_num": "(19) 3403-2800", "canal": "hfcsaude.com.br"},
    {"segmento": "8. Seguradoras, Saúde e Finanças", "nome": "Santa Casa de Misericórdia de Piracicaba", "cidade": "Piracicaba - SP", "endereco": "Av. Independência, 953 - Alto", "telefone": "(19) 3417-5000", "whatsapp_status": "Não (Central Telefônica)", "whatsapp_num": "", "canal": "santacasapiracicaba.com.br"},
    {"segmento": "8. Seguradoras, Saúde e Finanças", "nome": "Sicoob Cooplivre (Cooperativa Financeira)", "cidade": "Piracicaba / Capivari - SP", "endereco": "Av. Independência, 2323 - Alemães", "telefone": "(19) 3401-2300", "whatsapp_status": "Sim — Canal Cooperado", "whatsapp_num": "(19) 3401-2300", "canal": "sicoob.com.br"},
    {"segmento": "8. Seguradoras, Saúde e Finanças", "nome": "Sicredi União PR/SP (Regional)", "cidade": "Piracicaba / Limeira / RC", "endereco": "Av. Independência, 1250 - Alto", "telefone": "(19) 3437-9500", "whatsapp_status": "Sim — Canal Cooperado", "whatsapp_num": "(19) 3437-9500", "canal": "sicredi.com.br"},
    {"segmento": "8. Seguradoras, Saúde e Finanças", "nome": "Porto Seguro / Azul Seguros (Sucursal)", "cidade": "Piracicaba / Americana - SP", "endereco": "Av. Independência, 1850 - Higienópolis", "telefone": "(19) 3417-3000", "whatsapp_status": "Sim — Canal Porto", "whatsapp_num": "(19) 3417-3000", "canal": "portoseguro.com.br"},
]


def _construir_diretorio_inicial() -> list[dict]:
    itens: list[dict] = []
    for idx, raw in enumerate(DIRETORIO_PDF_INICIAL, start=1):
        norm = _normalizar_whatsapp_br(raw.get("whatsapp_num") or "")
        itens.append({
            "id": f"dir_{idx:03d}",
            "segmento": raw["segmento"],
            "nome": raw["nome"],
            "cidade": raw["cidade"],
            "endereco": raw["endereco"],
            "telefone": raw["telefone"],
            "whatsapp_status": raw["whatsapp_status"],
            "whatsapp_full": norm[0] if norm else "",
            "whatsapp_fmt": norm[1] if norm else "",
            "tem_whatsapp": bool(norm),
            "canal": raw["canal"],
        })
    return itens


def carregar_diretorio_contatos() -> list[dict]:
    os.makedirs(PASTA_DADOS, exist_ok=True)
    with ESTADO_LOCK:
        if not os.path.exists(ARQUIVO_DIRETORIO_CONTATOS):
            dados_iniciais = _construir_diretorio_inicial()
            with open(ARQUIVO_DIRETORIO_CONTATOS, "w", encoding="utf-8") as f:
                json.dump(dados_iniciais, f, ensure_ascii=False, indent=2)
            return dados_iniciais
        try:
            with open(ARQUIVO_DIRETORIO_CONTATOS, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, list) and dados:
                    return dados
        except Exception:
            pass
        dados_fallback = _construir_diretorio_inicial()
        with open(ARQUIVO_DIRETORIO_CONTATOS, "w", encoding="utf-8") as f:
            json.dump(dados_fallback, f, ensure_ascii=False, indent=2)
        return dados_fallback


def salvar_diretorio_contatos(lista: list[dict]) -> None:
    os.makedirs(PASTA_DADOS, exist_ok=True)
    with ESTADO_LOCK:
        with open(ARQUIVO_DIRETORIO_CONTATOS, "w", encoding="utf-8") as f:
            json.dump(lista, f, ensure_ascii=False, indent=2)

# ... (mantenha todas as funções auxiliares, calculadora, PDFs e rotas anteriores inalteradas) ...

ADMIN_CONTATOS_BODY = """
{% if aviso %}
  <div class="aviso">{{ aviso }}</div>
{% endif %}

<div class="card">
  <h3>Contatos — Diretório Consolidado Piracicaba e Região (8 Segmentos)</h3>
  <p style="margin:0 0 14px;font-size:13px;color:#cbd5e1;">
    Total na base: <strong>{{ total_geral }}</strong> empresas/escritórios &nbsp;|&nbsp;
    Com WhatsApp/número direto: <strong>{{ total_wpp }}</strong> &nbsp;|&nbsp;
    Exibidos no filtro: <strong>{{ contatos | length }}</strong>
  </p>

  <form method="get" action="/admin/contatos">
    <div class="grid-3">
      <div>
        <label for="f_seg">Segmento</label>
        <select id="f_seg" name="segmento">
          <option value="">Todos os 8 segmentos</option>
          {% for seg in segmentos %}
            <option value="{{ seg }}" {{ 'selected' if filtro_segmento == seg else '' }}>{{ seg }}</option>
          {% endfor %}
        </select>
      </div>
      <div>
        <label for="f_cid">Cidade</label>
        <input id="f_cid" type="text" name="cidade" value="{{ filtro_cidade }}" placeholder="Ex.: Piracicaba, Americana, Limeira..." />
      </div>
      <div>
        <label for="f_wpp">WhatsApp</label>
        <select id="f_wpp" name="whatsapp">
          <option value="" {{ 'selected' if filtro_wpp == '' else '' }}>Todos os contatos</option>
          <option value="sim" {{ 'selected' if filtro_wpp == 'sim' else '' }}>Apenas com WhatsApp</option>
          <option value="nao" {{ 'selected' if filtro_wpp == 'nao' else '' }}>Sem WhatsApp confirmado</option>
        </select>
      </div>
    </div>
    <div style="margin-top:12px;">
      <label for="f_busca">Buscar por nome, endereço ou telefone</label>
      <input id="f_busca" type="text" name="busca" value="{{ filtro_busca }}" placeholder="Digite o nome da empresa, escritório ou DDD..." />
    </div>
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;">
      <button type="submit" class="btn-prim">Filtrar Contatos</button>
      <a class="btn-sec" href="/admin/contatos">Limpar filtros</a>
    </div>
  </form>
</div>

<div class="card">
  <h3>Lista de Contatos ({{ contatos | length }})</h3>
  {% if contatos %}
    {% for item in contatos %}
      <div class="cliente-box">
        <div class="cliente-topo">
          <div class="cliente-nome">{{ item.nome }}</div>
          <span class="btn-sec" style="padding:4px 10px;font-size:11px;">
            {{ item.segmento }} | {{ item.cidade }}
          </span>
        </div>
        <div class="meta">
          <strong>Endereço:</strong> {{ item.endereco }}<br>
          <strong>Telefone:</strong> {{ item.telefone }} &nbsp;|&nbsp;
          <strong>WhatsApp:</strong> {{ item.whatsapp_status }} &nbsp;|&nbsp;
          <strong>Canal:</strong> {{ item.canal }}
        </div>
        <div class="acoes">
          {% if item.wpp_url %}
            <a class="btn-wpp-envio" href="{{ item.wpp_url }}" target="_blank" rel="noopener noreferrer">
              Abrir WhatsApp ({{ item.whatsapp_fmt }})
            </a>
          {% else %}
            <span class="btn-sec" style="padding:8px 12px;font-size:12px;opacity:0.7;">Sem WhatsApp direto</span>
          {% endif %}
        </div>
      </div>
    {% endfor %}
  {% else %}
    <p style="margin:0;font-size:13px;color:#94a3b8;">Nenhum contato encontrado com os filtros selecionados.</p>
  {% endif %}
</div>
"""


@app.route("/admin/contatos")
@exigir_admin
def admin_contatos():
    aviso = request.args.get("aviso") or ""
    filtro_segmento = (request.args.get("segmento") or "").strip()
    filtro_cidade = (request.args.get("cidade") or "").strip()
    filtro_wpp = (request.args.get("whatsapp") or "").strip().lower()
    filtro_busca = (request.args.get("busca") or "").strip()

    base = carregar_diretorio_contatos()
    segmentos = list(dict.fromkeys(i.get("segmento") or "" for i in base if i.get("segmento")))

    cid_norm = normalizar_texto(filtro_cidade)
    busca_norm = normalizar_texto(filtro_busca)

    msg_padrao = (
        f"Olá! Tudo bem? Sou da A.I.C - Agência de Investigação Charlie ({WHATSAPP_AIC_URL}). "
        "Atuamos com investigação particular e inteligência empresarial em Piracicaba e região "
        "com sigilo e conformidade legal."
    )

    filtrados: list[dict] = []
    for item in base:
        if filtro_segmento and item.get("segmento") != filtro_segmento:
            continue
        if cid_norm and cid_norm not in normalizar_texto(item.get("cidade") or ""):
            continue
        tem_wpp = bool(item.get("tem_whatsapp") and item.get("whatsapp_full"))
        if filtro_wpp == "sim" and not tem_wpp:
            continue
        if filtro_wpp == "nao" and tem_wpp:
            continue
        if busca_norm:
            alvo_busca = normalizar_texto(
                f"{item.get('nome', '')} {item.get('endereco', '')} {item.get('telefone', '')} {item.get('canal', '')}"
            )
            if busca_norm not in alvo_busca:
                continue

        view_item = dict(item)
        view_item["wpp_url"] = (
            _montar_url_whatsapp_saida(item["whatsapp_full"], msg_padrao)
            if tem_wpp
            else ""
        )
        filtrados.append(view_item)

    total_wpp = sum(1 for i in base if i.get("tem_whatsapp") and i.get("whatsapp_full"))

    corpo = render_template_string(
        ADMIN_CONTATOS_BODY,
        aviso=aviso,
        total_geral=len(base),
        total_wpp=total_wpp,
        segmentos=segmentos,
        contatos=filtrados,
        filtro_segmento=filtro_segmento,
        filtro_cidade=filtro_cidade,
        filtro_wpp=filtro_wpp,
        filtro_busca=filtro_busca,
    )
    return _render_admin_page("contatos", corpo)
