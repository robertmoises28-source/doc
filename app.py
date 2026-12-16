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
GATILHO_DISTANCIA_HOTEL_KM = Decimal("100.0")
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

CRITERIOS_SP_INVESTIGACAO = {
    "advocacia_familia": {
        "label": "Advocacia — Família / Divórcio / Guarda / Sucessões",
        "prioridade": "ALTA",
        "termos_busca": [
            "escritorio de advocacia",
            "advogados direito de familia",
            "advocacia",
        ],
    },
    "advocacia_trabalhista": {
        "label": "Advocacia — Trabalhista / Empresarial",
        "prioridade": "ALTA",
        "termos_busca": [
            "advocacia trabalhista",
            "advogado trabalhista",
            "advocacia empresarial",
        ],
    },
    "corporativo_rh": {
        "label": "Empresas — RH / Compliance / Auditoria Interna",
        "prioridade": "MÉDIA",
        "termos_busca": [
            "recursos humanos",
            "consultoria empresarial",
            "contabilidade",
        ],
    },
    "logistica_seguros": {
        "label": "Logística / Transportadoras / Seguradoras / Frota",
        "prioridade": "ALTA",
        "termos_busca": [
            "transportadora",
            "corretora de seguros",
            "logistica",
        ],
    },
    "localizacao_bens": {
        "label": "Cobrança / Recuperação de Crédito / Localização",
        "prioridade": "MÉDIA",
        "termos_busca": [
            "assessoria de cobranca",
            "recuperacao de credito",
            "imobiliaria",
        ],
    },
}

MODULOS_SEM_CAMPO = {
    "Levantamento de Dados",
    "Pesquisa de Antecedentes",
    "Antecedentes Criminais",
}

MODULOS_DESCONTO_DEZEMBRO = {
    "Trabalhista",
    "Conjugal",
    "Levantamento de Dados",
}

MODULOS = [
    "Levantamento de Dados",
    "Pesquisa de Antecedentes",
    "Trabalhista",
    "Conjugal",
    "Paradeiro de Pessoas e Bens",
    "Paradeiro de Pessoas",
    "Investigação Comportamental/Drogas",
    "Antecedentes Criminais",
    "Investigação Social",
]

CODIGOS_MODULO = {
    "Levantamento de Dados": "LDAT",
    "Pesquisa de Antecedentes": "PANT",
    "Trabalhista": "TRAB",
    "Conjugal": "CONJ",
    "Paradeiro de Pessoas e Bens": "PARA",
    "Paradeiro de Pessoas": "PARD",
    "Investigação Comportamental/Drogas": "COMP",
    "Antecedentes Criminais": "ANTE",
    "Investigação Social": "INVS",
}

DESCRICAO_MODULO_CONTRATO = {
    "Levantamento de Dados": (
        "levantamento documental, cadastral e de informações em fontes públicas e bases lícitas "
        "sem execução de trabalho de campo, com prazo de entrega de 48 horas"
    ),
    "Pesquisa de Antecedentes": (
        "pesquisa e consolidação de antecedentes em fontes públicas e registros lícitos "
        "sem execução de trabalho de campo, com prazo de entrega de 48 horas"
    ),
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
    "Paradeiro de Pessoas": (
        "diligências técnicas de alta complexidade voltadas à localização e apuração de paradeiro "
        "de pessoas em campo, mediante apuração lícita, acompanhamento e registro objetivo"
    ),
    "Investigação Comportamental/Drogas": (
        "diligências técnicas de investigação comportamental e apuração de rotina, hábitos, "
        "frequência a locais e possível exposição ou uso de substâncias ilícitas/drogas em locais públicos"
    ),
    "Antecedentes Criminais": (
        "pesquisa e consolidação de antecedentes em fontes públicas e registros lícitos "
        "sem necessidade de trabalho de campo, com prazo de entrega de 48 horas"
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

PASSAGENS_REFERENCIA_SP = {
    "AC": Decimal("2450.00"), "AL": Decimal("1650.00"), "AP": Decimal("2300.00"),
    "AM": Decimal("2200.00"), "BA": Decimal("1250.00"), "CE": Decimal("1550.00"),
    "DF": Decimal("780.00"), "ES": Decimal("820.00"), "GO": Decimal("790.00"),
    "MA": Decimal("1750.00"), "MT": Decimal("1150.00"), "MS": Decimal("920.00"),
    "MG": Decimal("680.00"), "PA": Decimal("1850.00"), "PB": Decimal("1620.00"),
    "PR": Decimal("560.00"), "PE": Decimal("1520.00"), "PI": Decimal("1700.00"),
    "RJ": Decimal("540.00"), "RN": Decimal("1650.00"), "RS": Decimal("790.00"),
    "RO": Decimal("2100.00"), "RR": Decimal("2650.00"), "SC": Decimal("620.00"),
    "SE": Decimal("1580.00"), "TO": Decimal("1480.00"),
}

CAPITAIS_UF = {
    "AC": ("Rio Branco", -9.97499, -67.8243),
    "AL": ("Maceió", -9.66599, -35.735),
    "AP": ("Macapá", 0.034934, -51.0694),
    "AM": ("Manaus", -3.11903, -60.0217),
    "BA": ("Salvador", -12.9714, -38.5014),
    "CE": ("Fortaleza", -3.71722, -38.5433),
    "DF": ("Brasília", -15.7939, -47.8828),
    "ES": ("Vitória", -20.3155, -40.3128),
    "GO": ("Goiânia", -16.6869, -49.2648),
    "MA": ("São Luís", -2.53073, -44.3068),
    "MT": ("Cuiabá", -15.601, -56.0974),
    "MS": ("Campo Grande", -20.4697, -54.6201),
    "MG": ("Belo Horizonte", -19.9167, -43.9345),
    "PA": ("Belém", -1.45502, -48.5024),
    "PB": ("João Pessoa", -7.1195, -34.845),
    "PR": ("Curitiba", -25.4284, -49.2733),
    "PE": ("Recife", -8.04756, -34.877),
    "PI": ("Teresina", -5.08921, -42.8016),
    "RJ": ("Rio de Janeiro", -22.9068, -43.1729),
    "RN": ("Natal", -5.79448, -35.211),
    "RS": ("Porto Alegre", -30.0346, -51.2177),
    "RO": ("Porto Velho", -8.76077, -63.9039),
    "RR": ("Boa Vista", 2.82351, -60.6758),
    "SC": ("Florianópolis", -27.5954, -48.548),
    "SP": ("São Paulo", -23.5505, -46.6333),
    "SE": ("Aracaju", -10.9472, -37.0731),
    "TO": ("Palmas", -10.2491, -48.3243),
}

NOMES_PARA_UF = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM",
    "bahia": "BA", "ceara": "CE", "distrito federal": "DF", "espirito santo": "ES",
    "goias": "GO", "maranhao": "MA", "mato grosso": "MT", "mato grosso do sul": "MS",
    "minas gerais": "MG", "para": "PA", "paraiba": "PB", "parana": "PR",
    "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ", "rio grande do norte": "RN",
    "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR", "santa catarina": "SC",
    "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO",
}

PRACAS_PEDAGIO_SP = [
    ("Charqueada / Águas de São Pedro (SP-308 / SP-304)", -22.5485, -47.7680, Decimal("7.40")),
    ("Saltinho (SP-308)", -22.8458, -47.6244, Decimal("11.40")),
    ("Capivari (SP-308)", -22.9765, -47.5236, Decimal("11.40")),
    ("Santa Bárbara d'Oeste (SP-304)", -22.7539, -47.4142, Decimal("11.80")),
    ("Sumaré / Hortolândia (SP-330 Anhanguera)", -22.8390, -47.2115, Decimal("13.90")),
    ("Valinhos / Vinhedo (SP-330 Anhanguera)", -23.0142, -46.9936, Decimal("13.90")),
    ("Campo Limpo Paulista / Caieiras (SP-348 Bandeirantes)", -23.2580, -46.7940, Decimal("14.60")),
    ("Perus / Franco da Rocha (SP-348 Bandeirantes)", -23.3680, -46.7420, Decimal("14.60")),
    ("Rio Claro (SP-310 Washington Luís)", -22.4450, -47.5580, Decimal("12.60")),
    ("Araras (SP-330 Anhanguera)", -22.3560, -47.3840, Decimal("13.90")),
    ("Pirassununga (SP-330 Anhanguera)", -21.9950, -47.4250, Decimal("13.90")),
    ("São Carlos / Itirapina (SP-310 Washington Luís)", -22.1480, -47.7420, Decimal("12.60")),
    ("Araraquara (SP-310 Washington Luís)", -21.7940, -48.1760, Decimal("12.60")),
    ("Jaboticabal / Guariba (SP-333 / SP-326)", -21.3560, -48.3520, Decimal("12.10")),
    ("Itu (SP-075)", -23.2640, -47.2990, Decimal("12.90")),
    ("Boituva (SP-280 Castelo Branco)", -23.2830, -47.6740, Decimal("13.40")),
    ("Araçariguama / São Roque (SP-280 Castelo Branco)", -23.4370, -47.0630, Decimal("13.40")),
    ("Itatiba (SP-065 Dom Pedro I)", -23.0050, -46.8420, Decimal("15.20")),
    ("Igaratá (SP-065 Dom Pedro I)", -23.2040, -46.1560, Decimal("15.20")),
    ("Jacareí / São José dos Campos (SP-070 Carvalho Pinto)", -23.2620, -45.9280, Decimal("14.40")),
    ("Cubatão / Imigrantes (SP-160)", -23.8420, -46.4250, Decimal("29.80")),
    ("Jaú / Brotas (SP-225)", -22.2950, -48.5580, Decimal("11.90")),
    ("Agudos / Bauru (SP-225)", -22.3340, -48.9860, Decimal("11.90")),
]

BAIRROS_PIRACICABA_COORDS = {
    "jd primavera": (-22.6940472, -47.6552268),
    "jardim primavera": (-22.6940472, -47.6552268),
    "centro": (-22.7253, -47.6492),
    "cidade jardim": (-22.7125, -47.6578),
    "paulista": (-22.7248, -47.6352),
    "alem": (-22.7356, -47.6465),
    "bairro alemao": (-22.7356, -47.6465),
    "vila rezende": (-22.7089, -47.6612),
    "piracicamirim": (-22.7421, -47.6845),
    "nova piracicaba": (-22.7164, -47.6742),
    "sao dimitri": (-22.7015, -47.6520),
    "santa teresinha": (-22.6812, -47.6689),
    "areiao": (-22.7510, -47.6410),
    "campestre": (-22.7565, -47.6590),
    "monaco": (-22.7040, -47.6385),
    "higienopolis": (-22.7180, -47.6415),
    "do parque": (-22.7110, -47.6280),
    "bairro alto": (-22.7310, -47.6580),
    "morumbi": (-22.7285, -47.6755),
    "bosque da saude": (-22.6985, -47.6440),
    "unileste": (-22.7055, -47.6195),
    "santa rosa": (-22.7495, -47.6210),
    "jaragua": (-22.7380, -47.6140),
    "agua branca": (-22.6880, -47.6790),
    "tupi": (-22.6795, -47.6020),
    "anhumas": (-22.7850, -47.7420),
    "guamium": (-22.7640, -47.5680),
    "ponte do cacau": (-22.7720, -47.6640),
}

COORDS_CIDADES_REFERENCIA = {
    "charqueada": (-22.5125, -47.7786),
    "aguas de sao pedro": (-22.5989, -47.8722),
    "sao pedro": (-22.5497, -47.9169),
    "saltinho": (-22.8458, -47.6244),
    "rio das pedras": (-22.8414, -47.6097),
    "capivari": (-22.9942, -47.5067),
    "mombuca": (-22.9369, -47.5608),
    "rafard": (-23.0114, -47.5300),
    "santa barbara d'oeste": (-22.7539, -47.4142),
    "santa barbara d oeste": (-22.7539, -47.4142),
    "americana": (-22.7392, -47.3314),
    "nova odessa": (-22.7808, -47.2953),
    "sumare": (-22.8219, -47.2669),
    "hortolandia": (-22.8583, -47.2200),
    "campinas": (-22.9099, -47.0626),
    "limeira": (-22.5647, -47.4017),
    "iracemapolis": (-22.5808, -47.5208),
    "cordeiropolis": (-22.4814, -47.4567),
    "rio claro": (-22.4108, -47.5608),
    "araras": (-22.3572, -47.3842),
    "leme": (-22.1856, -47.3903),
    "pirassununga": (-21.9958, -47.4258),
    "sao carlos": (-22.0175, -47.8908),
    "araraquara": (-21.7947, -48.1767),
    "bauru": (-22.3246, -49.0871),
    "jau": (-22.2958, -48.5589),
    "brotas": (-22.2833, -48.1264),
    "itu": (-23.2642, -47.2992),
    "salto": (-23.2028, -47.2869),
    "indaiatuba": (-23.0903, -47.2181),
    "sorocaba": (-23.5017, -47.4526),
    "jundiai": (-23.1857, -46.8978),
    "sao paulo": (-23.5505, -46.6333),
    "santos": (-23.9608, -46.3336),
    "sao jose dos campos": (-23.1791, -45.8872),
    "ribeirao preto": (-21.1775, -47.8103),
    "franca": (-20.5386, -47.4008),
    "sao jose do rio preto": (-20.8197, -49.3794),
    "presidente prudente": (-22.1256, -51.3889),
    "marilia": (-22.2139, -49.9458),
    "assis": (-22.6619, -50.4117),
    "ourinhos": (-22.9794, -49.8706),
    "botucatu": (-22.8858, -48.4450),
    "avare": (-23.0986, -48.9258),
    "itapetininga": (-23.5917, -48.0531),
    "tatui": (-23.3567, -47.8561),
    "boituva": (-23.2833, -47.6744),
    "cerquilho": (-23.1656, -47.7436),
    "tiete": (-23.1028, -47.7131),
    "laranjal paulista": (-23.0528, -47.8350),
    "conchas": (-23.0169, -48.0131),
    "anhembi": (-22.7889, -48.1306),
    "sao manuel": (-22.7311, -48.5719),
    "lencois paulista": (-22.5981, -48.8000),
    "agudos": (-22.4694, -48.9889),
    "promissao": (-21.5356, -49.8550),
    "lins": (-21.6789, -49.7669),
    "aracatuba": (-21.2089, -50.4328),
    "birigui": (-21.2886, -50.3400),
    "fernandopolis": (-20.2839, -50.2464),
    "votuporanga": (-20.4228, -49.9728),
    "catanduva": (-21.1378, -48.9747),
    "bebedouro": (-20.9492, -48.4789),
    "barretos": (-20.5569, -48.5678),
    "mococa": (-21.4664, -47.0056),
    "sao joao da boa vista": (-21.9689, -46.7978),
    "mogi guacu": (-22.3711, -46.9428),
    "mogi mirim": (-22.4319, -46.9578),
    "itapira": (-22.4358, -46.8222),
    "amparo": (-22.7031, -46.7656),
    "serra negra": (-22.6125, -46.7019),
    "socorro": (-22.5917, -46.5289),
    "braganca paulista": (-22.9528, -46.5422),
    "atibaia": (-23.1172, -46.5503),
    "mairipora": (-23.3186, -46.5872),
    "guarulhos": (-23.4543, -46.5337),
    "osasco": (-23.5325, -46.7917),
    "santo andre": (-23.6639, -46.5383),
    "sao bernardo do campo": (-23.6914, -46.5646),
    "sao caetano do sul": (-23.6226, -46.5548),
    "diadema": (-23.6861, -46.6208),
    "maua": (-23.6678, -46.4614),
    "suzano": (-23.5425, -46.3108),
    "mogi das cruzes": (-23.5228, -46.1883),
    "taubate": (-23.0264, -45.5553),
    "pindamonhangaba": (-22.9239, -45.4617),
    "guaratingueta": (-22.8164, -45.1925),
    "lorena": (-22.7325, -45.1206),
    "cruzeiro": (-22.5778, -44.9608),
    "caraguatatuba": (-23.6203, -45.4131),
    "sao sebastiao": (-23.7606, -45.4097),
    "ilhabela": (-23.7781, -45.3581),
    "ubatuba": (-23.4339, -45.0711),
    "praia grande": (-24.0058, -46.4028),
    "sao vicente": (-23.9631, -46.3919),
    "guaruja": (-23.9931, -46.2564),
    "cubatao": (-23.8950, -46.4253),
    "itanhaem": (-24.1831, -46.7889),
    "peruibe": (-24.3175, -46.9983),
    "registro": (-24.4878, -47.8439),
}

MESES_PT = {
    1: "janeiro", 2: "fevereiro", 3: "março", 4: "abril",
    5: "maio", 6: "junho", 7: "julho", 8: "agosto",
    9: "setembro", 10: "outubro", 11: "novembro", 12: "dezembro",
}

COR_PRIMARIA = colors.HexColor("#0f172a")
COR_DESTAQUE = colors.HexColor("#0369a1")
COR_FUNDO_CAB = colors.HexColor("#f1f5f9")
COR_BORDA = colors.HexColor("#cbd5e1")
COR_TEXTO_SUAVE = colors.HexColor("#475569")


def _dec(valor) -> Decimal:
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor if valor is not None else "0"))


def _arredondar_centavos(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def eh_servico_sem_campo(modulo: str | None) -> bool:
    return (modulo or "").strip() in MODULOS_SEM_CAMPO


def desconto_dezembro_ativo(modulo: str | None, dt: datetime | None = None) -> bool:
    ref = dt or agora_br()
    return ref.month == 12 and (modulo or "").strip() in MODULOS_DESCONTO_DEZEMBRO


def normalizar_texto(texto: str) -> str:
    limpo = re.sub(r"\s+", " ", texto or "").strip().lower()
    return "".join(
        ch for ch in unicodedata.normalize("NFD", limpo)
        if unicodedata.category(ch) != "Mn"
    )


def slug_modulo(modulo: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", normalizar_texto(modulo)).strip("-")


def modulo_por_slug(slug: str | None) -> str | None:
    if not slug:
        return None
    slug_limpo = normalizar_texto(slug)
    for m in MODULOS:
        if slug_modulo(m) == slug_limpo:
            return m
    return None


def normalizar_uf(uf_raw: str) -> str:
    txt = normalizar_texto(uf_raw)
    if not txt:
        return "SP"
    mapa_estados = {
        "ac": "AC", "acre": "AC",
        "al": "AL", "alagoas": "AL",
        "ap": "AP", "amapa": "AP",
        "am": "AM", "amazonas": "AM",
        "ba": "BA", "bahia": "BA",
        "ce": "CE", "ceara": "CE",
        "df": "DF", "distrito federal": "DF",
        "es": "ES", "espirito santo": "ES",
        "go": "GO", "goias": "GO",
        "ma": "MA", "maranhao": "MA",
        "mt": "MT", "mato grosso": "MT",
        "ms": "MS", "mato grosso do sul": "MS",
        "mg": "MG", "minas gerais": "MG",
        "pa": "PA", "para": "PA",
        "pb": "PB", "paraiba": "PB",
        "pr": "PR", "parana": "PR",
        "pe": "PE", "pernambuco": "PE",
        "pi": "PI", "piaui": "PI",
        "rj": "RJ", "rio de janeiro": "RJ",
        "rn": "RN", "rio grande do norte": "RN",
        "rs": "RS", "rio grande do sul": "RS",
        "ro": "RO", "rondonia": "RO",
        "rr": "RR", "roraima": "RR",
        "sc": "SC", "santa catarina": "SC",
        "sp": "SP", "sao paulo": "SP",
        "se": "SE", "sergipe": "SE",
        "to": "TO", "tocantins": "TO",
    }
    if txt in mapa_estados:
        return mapa_estados[txt]
    m = re.search(r"\b([a-z]{2})\b", txt)
    if m and m.group(1) in mapa_estados:
        return mapa_estados[m.group(1)]
    return uf_raw.strip().upper()[:2] or "SP"


def _resolver_cidade_e_uf(cidade: str, uf: str) -> tuple[str, str, bool]:
    cidade_limpa = (cidade or "").strip()
    uf_limpa = normalizar_uf(uf)
    c_norm = normalizar_texto(cidade_limpa)

    if c_norm in NOMES_PARA_UF:
        uf_corrigida = NOMES_PARA_UF[c_norm]
        capital_nome, _, _ = CAPITAIS_UF[uf_corrigida]
        return capital_nome, uf_corrigida, True

    return cidade_limpa, uf_limpa, False


def valor_hora_por_modulo_e_local(modulo: str, cidade: str, uf: str) -> Decimal:
    mod_limpo = (modulo or "").strip()
    cidade_norm = normalizar_texto(cidade)
    uf_limpa = normalizar_uf(uf)
    em_piracicaba = cidade_norm == "piracicaba" and uf_limpa == "SP"
    fora_de_sp = bool(uf_limpa) and uf_limpa != "SP"

    if mod_limpo == "Investigação Comportamental/Drogas":
        if fora_de_sp:
            return VALOR_HORA_COMPORTAMENTAL_FORA_SP
        if em_piracicaba:
            return VALOR_HORA_COMPORTAMENTAL_PIRACICABA
        return VALOR_HORA_COMPORTAMENTAL_FORA_PIRACICABA_SP

    if mod_limpo == "Paradeiro de Pessoas":
        if fora_de_sp:
            return VALOR_HORA_PARADEIRO_FORA_SP
        if em_piracicaba:
            return VALOR_HORA_PARADEIRO_PIRACICABA
        return VALOR_HORA_PARADEIRO_FORA_PIRACICABA_SP

    return VALOR_HORA_FORA_SP if fora_de_sp else VALOR_HORA_SP


def slug_pasta_cliente(nome_razao: str, cliente_id: str) -> str:
    base = normalizar_texto(nome_razao)
    base = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    if not base:
        base = "cliente"
    return f"{base[:45]}_{cliente_id[:6]}"


def formatar_brl(valor: float | Decimal) -> str:
    val = _arredondar_centavos(_dec(valor))
    s = f"{val:,.2f}"
    return f"R$ {s.replace(',', 'X').replace('.', ',').replace('X', '.')}"


def formatar_numero_br(quantia: float | Decimal) -> str:
    val = _arredondar_centavos(_dec(quantia))
    s = f"{val:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def arredondar_comercial(valor: Decimal, modo: str = "dezena") -> Decimal:
    modo_limpo = (modo or "dezena").strip().lower()
    if modo_limpo == "exato":
        return _arredondar_centavos(valor)
    if modo_limpo == "centena":
        return (valor / Decimal("100.00")).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * Decimal("100.00")
    return (valor / Decimal("10.00")).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * Decimal("10.00")


def extrair_dias_corridos(prazo_raw: str | None) -> int:
    texto = (prazo_raw or "").strip()
    m = re.search(r"(\d+)", texto)
    if m:
        return max(1, int(m.group(1)))
    return 20


def formatar_prazo_dias(prazo_raw: str | None) -> str:
    limpo = re.sub(r"\s+", " ", (prazo_raw or "").strip())
    if not limpo:
        return PRAZO_PADRAO_CASO
    if re.fullmatch(r"\d+", limpo):
        qtd = int(limpo)
        return f"{qtd} {'dia' if qtd == 1 else 'dias'} corridos"
    if re.fullmatch(r"\d+\s*dias?", limpo, flags=re.IGNORECASE):
        return f"{limpo} corridos"
    return limpo


def data_extenso_br(dt: datetime) -> str:
    return f"{dt.day:02d} de {MESES_PT[dt.month]} de {dt.year}"


def parse_valor_moeda(valor_str: str) -> float | None:
    if not valor_str:
        return None
    limpo = re.sub(r"[^\d,\.]", "", str(valor_str).strip())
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


def limpar_nome_arquivo(prefixo: str, identificador: str, ext: str = "pdf") -> str:
    ext_limpa = (ext or "pdf").lstrip(".").lower()
    limpo = re.sub(r"[^A-Za-z0-9_-]+", "_", (identificador or "").strip())[:35].strip("_")
    base = limpo if limpo else prefixo
    return f"{prefixo}_{base}.{ext_limpa}"


def _normalizar_whatsapp_br(raw_num: str) -> tuple[str, str, str] | None:
    if not raw_num:
        return None
    digitos = re.sub(r"\D", "", str(raw_num))
    if not digitos:
        return None

    if digitos.startswith("0055") and len(digitos) in (14, 15):
        digitos = digitos[4:]
    elif digitos.startswith("55") and len(digitos) in (12, 13):
        digitos = digitos[2:]

    if digitos.startswith("0") and len(digitos) in (11, 12):
        digitos = digitos[1:]

    if len(digitos) not in (10, 11):
        return None

    ddd = digitos[:2]
    if not ("11" <= ddd <= "99"):
        return None

    local = digitos[2:]
    if len(set(local)) <= 1:
        return None

    if len(digitos) == 11:
        if local[0] != "9":
            return None
        full_55 = f"55{digitos}"
        fmt = f"+55 ({ddd}) {local[:5]}-{local[5:]}"
        return full_55, fmt, "Celular"

    if local[0] in ("6", "7", "8", "9"):
        digitos_cel = f"{ddd}9{local}"
        full_55 = f"55{digitos_cel}"
        fmt = f"+55 ({ddd}) 9{local[:4]}-{local[4:]}"
        return full_55, fmt, "Celular"

    if local[0] in ("2", "3", "4", "5"):
        full_55 = f"55{digitos}"
        fmt = f"+55 ({ddd}) {local[:4]}-{local[4:]}"
        return full_55, fmt, "Fixo"

    return None


def _montar_url_whatsapp_saida(destino_55: str, mensagem: str) -> str:
    msg_limpa = (mensagem or "").strip()
    return f"https://wa.me/{destino_55}?text={urllib.parse.quote(msg_limpa)}"


def _montar_url_wa_me_cliente(telefone: str) -> str:
    norm = _normalizar_whatsapp_br(telefone or "")
    if norm:
        return f"https://wa.me/{norm[0]}"
    dig = re.sub(r"\D", "", telefone or "")
    if not dig:
        return ""
    if dig.startswith("0055") and len(dig) > 4:
        dig = dig[4:]
    if not dig.startswith("55"):
        dig = f"55{dig}"
    return f"https://wa.me/{dig}"


def _extrair_contatos_de_texto(texto: str) -> list[tuple[str, str, str]]:
    achados: list[tuple[str, str, str]] = []
    vistos: set[str] = set()
    if not texto:
        return achados

    texto_limpo = html_lib.unescape(re.sub(r"<[^>]+>", " ", str(texto)))

    for m_link in re.findall(
        r"(?:wa\.me/|phone=|whatsapp\.com/send\?phone=)\+?(\d{10,15})",
        texto_limpo,
        re.IGNORECASE,
    ):
        norm = _normalizar_whatsapp_br(m_link)
        if norm and norm[0] not in vistos and norm[0] not in MEUS_NUMEROS_IGNORAR:
            vistos.add(norm[0])
            achados.append(norm)

    padrao_br = (
        r"(?:(?:\+?0{0,2}55)\s*[-.]?\s*)?"
        r"(?:\(?0?[1-9]\d\)?\s*[-.]?\s*)"
        r"(?:9\s*[-.]?\s*)?\d{4}\s*[-.\s/]?\s*\d{4}"
    )
    for m_tel in re.findall(padrao_br, texto_limpo):
        norm = _normalizar_whatsapp_br(m_tel)
        if norm and norm[0] not in vistos and norm[0] not in MEUS_NUMEROS_IGNORAR:
            vistos.add(norm[0])
            achados.append(norm)

    for parte in re.split(r"[;|,]+", texto_limpo):
        norm = _normalizar_whatsapp_br(parte)
        if norm and norm[0] not in vistos and norm[0] not in MEUS_NUMEROS_IGNORAR:
            vistos.add(norm[0])
            achados.append(norm)

    return achados


def _limpar_titulo_resultado(titulo: str, ramo: str, cidade: str) -> str:
    t = html_lib.unescape(re.sub(r"<[^>]+>", " ", titulo or "")).strip()
    t = re.split(
        r"\s+[-–|•]\s+(?:telefone|whatsapp|fone|contato|endereço|endereco|mapa|google|duckduckgo|bing)\b",
        t,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    t = re.sub(r"\s+", " ", t).strip(" -–|•·:;,.")
    if not t or len(t) < 3:
        t = f"{ramo.title()} — {cidade.title()}"
    return t[:110]


def _buscar_via_gemini_search(ramo: str, cidade: str, uf: str) -> tuple[list[dict], list[str], list[str]]:
    achados: list[dict] = []
    fontes: list[str] = []
    diagnostico: list[str] = []

    if not (HAS_GEMINI and GEMINI_API_KEY):
        if not GEMINI_API_KEY:
            diagnostico.append("GEMINI_API_KEY não configurada")
        elif not HAS_GEMINI:
            diagnostico.append("Biblioteca google-genai não instalada")
        return achados, fontes, diagnostico

    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        prompt = (
            f"Pesquise na web e liste até 20 empresas, escritórios ou estabelecimentos reais de '{ramo}' "
            f"na cidade de {cidade} - {uf}, Brasil, que divulguem telefone comercial ou WhatsApp público.\n"
            f"Retorne APENAS uma lista pura, uma linha por empresa, exatamente neste formato:\n"
            f"Nome da Empresa | (DDD) XXXXX-XXXX | Endereço ou Bairro\n"
            f"Não invente números. Se não encontrar telefone real para um local, não inclua na lista."
        )

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                tools=[{"google_search": {}}],
                temperature=0.1,
            ),
        )

        texto_resp = response.text or ""
        for linha in texto_resp.splitlines():
            linha_limpa = re.sub(r"^[\s\-\*\d\.\)]+", "", linha).strip()
            if not linha_limpa or "|" not in linha_limpa:
                continue
            partes = [p.strip() for p in linha_limpa.split("|")]
            nome_emp = partes[0] if len(partes) >= 1 else ""
            tel_raw = partes[1] if len(partes) >= 2 else linha_limpa
            end_emp = partes[2] if len(partes) >= 3 and partes[2] else f"{cidade} - {uf}"

            contatos = _extrair_contatos_de_texto(f"{tel_raw} {linha_limpa}")
            if nome_emp and contatos:
                for full_55, tel_fmt, tipo_linha in contatos[:2]:
                    achados.append({
                        "nome": nome_emp[:110],
                        "whatsapp_full": full_55,
                        "whatsapp_fmt": tel_fmt,
                        "tipo_linha": tipo_linha,
                        "endereco": end_emp[:120],
                        "fonte": "Gemini + Google Search",
                        "link": "",
                    })

        if achados:
            fontes.append("Gemini + Google Search")
        else:
            diagnostico.append("Gemini sem contatos válidos na resposta")
    except Exception as e:
        diagnostico.append(f"Gemini erro: {type(e).__name__}")

    return achados, fontes, diagnostico


def _mapear_tags_osm_por_ramo(ramo_sem_acento: str) -> list[str]:
    tags_extra: list[str] = []
    if any(p in ramo_sem_acento for p in ("advog", "advoc", "jurid", "oab")):
        tags_extra.extend(['["office"="lawyer"]', '["amenity"="courthouse"]'])
    if any(p in ramo_sem_acento for p in ("contab", "escritorio", "consultor", "recursos humanos", "rh", "compliance")):
        tags_extra.extend(['["office"="accountant"]', '["office"="company"]', '["office"]'])
    if any(p in ramo_sem_acento for p in ("transport", "logistic", "segur", "frota")):
        tags_extra.extend(['["office"="company"]', '["amenity"="logistics"]'])
    if any(p in ramo_sem_acento for p in ("cobran", "credito", "imob")):
        tags_extra.extend(['["office"="estate_agent"]', '["office"="company"]'])
    if any(p in ramo_sem_acento for p in ("mecan", "oficina", "auto", "carro")):
        tags_extra.extend(['["shop"="car_repair"]', '["shop"="car"]'])
    if any(p in ramo_sem_acento for p in ("sorvet", "acai", "lanch", "restaur", "pizz", "padar")):
        tags_extra.extend([
            '["amenity"="ice_cream"]',
            '["amenity"="restaurant"]',
            '["amenity"="fast_food"]',
            '["shop"="bakery"]',
        ])
    if any(p in ramo_sem_acento for p in ("clinic", "medic", "dent", "odont", "farmac", "saude")):
        tags_extra.extend([
            '["amenity"="clinic"]',
            '["amenity"="dentist"]',
            '["amenity"="pharmacy"]',
            '["amenity"="doctors"]',
        ])
    if any(p in ramo_sem_acento for p in ("academia", "pilates", "crossfit")):
        tags_extra.append('["leisure"="fitness_centre"]')
    return list(dict.fromkeys(tags_extra))


def _buscar_web_aberta_sem_chave(ramo: str, cidade: str, uf: str, headers_nav: dict) -> tuple[list[dict], list[str], list[str]]:
    achados: list[dict] = []
    fontes: list[str] = []
    diagnostico: list[str] = []

    if not (HAS_REQUESTS and requests):
        return achados, fontes, diagnostico

    consultas = [
        f'"{ramo}" "{cidade}" {uf} telefone OR whatsapp',
        f"{ramo} {cidade} {uf} (19 OR 11 OR 14 OR 15 OR 16 OR 17 OR 18 OR 21 OR 31 OR 41 OR 48 OR 51 OR 61 OR 62 OR 71 OR 81 OR 85)",
    ]

    for q in consultas:
        try:
            r_ddg = requests.get(
                "https://html.duckduckgo.com/html/",
                params={"q": q},
                headers=headers_nav,
                timeout=7,
            )
            if r_ddg.status_code == 200 and r_ddg.text:
                if "anomaly-modal" in r_ddg.text or "bots use duckduckgo" in r_ddg.text.lower():
                    diagnostico.append("DDG bloqueou IP nuvem")
                else:
                    blocos = re.findall(
                        r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*>(.*?)</a>.*?<a[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>',
                        r_ddg.text,
                        re.DOTALL | re.IGNORECASE,
                    )
                    adicionou = False
                    for tit_raw, snip_raw in blocos[:20]:
                        tit = _limpar_titulo_resultado(tit_raw, ramo, cidade)
                        snip = html_lib.unescape(re.sub(r"<[^>]+>", " ", snip_raw or ""))
                        contatos = _extrair_contatos_de_texto(f"{tit} {snip}")
                        for full_55, tel_fmt, tipo_linha in contatos[:2]:
                            achados.append({
                                "nome": tit,
                                "whatsapp_full": full_55,
                                "whatsapp_fmt": tel_fmt,
                                "tipo_linha": tipo_linha,
                                "endereco": f"{cidade} - {uf}",
                                "fonte": "Web Aberta (DDG)",
                                "link": "",
                            })
                            adicionou = True
                    if adicionou:
                        fontes.append("Web Aberta (DDG)")
                    else:
                        diagnostico.append(f"DDG {len(blocos)} blocos sem tel")
            else:
                diagnostico.append(f"DDG HTTP {r_ddg.status_code}")
        except Exception as e:
            diagnostico.append(f"DDG erro: {type(e).__name__}")

        try:
            r_bing = requests.get(
                "https://www.bing.com/search",
                params={"q": q, "setlang": "pt-BR", "cc": "BR"},
                headers=headers_nav,
                timeout=7,
            )
            if r_bing.status_code == 200 and r_bing.text:
                titulos = re.findall(
                    r'<li class="b_algo"[^>]*>.*?<h2><a[^>]*>(.*?)</a></h2>(.*?)</li>',
                    r_bing.text,
                    re.DOTALL | re.IGNORECASE,
                )
                adicionou_b = False
                for tit_raw, corpo_raw in titulos[:20]:
                    tit = _limpar_titulo_resultado(tit_raw, ramo, cidade)
                    corpo = html_lib.unescape(re.sub(r"<[^>]+>", " ", corpo_raw or ""))
                    contatos = _extrair_contatos_de_texto(f"{tit} {corpo}")
                    for full_55, tel_fmt, tipo_linha in contatos[:2]:
                        achados.append({
                            "nome": tit,
                            "whatsapp_full": full_55,
                            "whatsapp_fmt": tel_fmt,
                            "tipo_linha": tipo_linha,
                            "endereco": f"{cidade} - {uf}",
                            "fonte": "Web Aberta (Bing)",
                            "link": "",
                        })
                        adicionou_b = True
                if adicionou_b:
                    fontes.append("Web Aberta (Bing)")
                else:
                    diagnostico.append(f"Bing {len(titulos)} itens sem tel")
            else:
                diagnostico.append(f"Bing HTTP {r_bing.status_code}")
        except Exception as e:
            diagnostico.append(f"Bing erro: {type(e).__name__}")

        if len(achados) >= 15:
            break

    return achados, list(dict.fromkeys(fontes)), list(dict.fromkeys(diagnostico))


def _buscar_osm_e_cnpj(
    ramo_limpo: str,
    ramo_sem_acento: str,
    cidade_limpa: str,
    uf_limpa: str,
    dest_lat: float | None,
    dest_lon: float | None,
    headers_nav: dict,
) -> tuple[list[dict], list[str], list[str]]:
    achados: list[dict] = []
    fontes: list[str] = []
    diagnostico: list[str] = []

    if not (HAS_REQUESTS and requests):
        return achados, fontes, diagnostico

    try:
        r_nom = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": f"{ramo_limpo}, {cidade_limpa}, {uf_limpa}, Brasil",
                "format": "jsonv2",
                "addressdetails": 1,
                "extratags": 1,
                "limit": 45,
                "countrycodes": "br",
            },
            headers=headers_nav,
            timeout=7,
        )
        if r_nom.status_code == 200:
            dados_nom = r_nom.json() or []
            achou_nom = False
            for el in dados_nom:
                extratags = el.get("extratags") or {}
                nome = (el.get("name") or (el.get("display_name") or "").split(",")[0]).strip()
                raw_tel = " ; ".join(
                    str(extratags.get(k) or "")
                    for k in (
                        "contact:whatsapp",
                        "whatsapp",
                        "contact:mobile",
                        "mobile",
                        "contact:phone",
                        "phone",
                        "telephone",
                    )
                )
                contatos = _extrair_contatos_de_texto(raw_tel)
                if nome and contatos:
                    achou_nom = True
                    addr = el.get("address") or {}
                    end_partes = [
                        p for p in [
                            addr.get("road"),
                            addr.get("house_number"),
                            addr.get("suburb"),
                            f"{cidade_limpa}-{uf_limpa}",
                        ] if p
                    ]
                    for full_55, tel_fmt, tipo_linha in contatos[:2]:
                        achados.append({
                            "nome": nome,
                            "whatsapp_full": full_55,
                            "whatsapp_fmt": tel_fmt,
                            "tipo_linha": tipo_linha,
                            "endereco": ", ".join(end_partes),
                            "fonte": "OpenStreetMap",
                            "link": "",
                        })
            if achou_nom:
                fontes.append("Nominatim OSM")
            else:
                diagnostico.append(f"Nominatim {len(dados_nom)} locais sem tel")
        else:
            diagnostico.append(f"Nominatim HTTP {r_nom.status_code}")
    except Exception as e:
        diagnostico.append(f"Nominatim erro: {type(e).__name__}")

    if dest_lat is not None and dest_lon is not None:
        tags_osm = _mapear_tags_osm_por_ramo(ramo_sem_acento)
        partes_query = []
        for t_osm in tags_osm:
            partes_query.append(f"node{t_osm}(around:50000,{dest_lat},{dest_lon});")
            partes_query.append(f"way{t_osm}(around:50000,{dest_lat},{dest_lon});")

        palavras_chave = [p for p in re.split(r"\s+", ramo_sem_acento) if len(p) >= 3]
        if not palavras_chave and ramo_sem_acento:
            palavras_chave = [ramo_sem_acento]
        for pk in palavras_chave[:2]:
            pk_esc = re.escape(pk)
            partes_query.append(f'node["name"~"{pk_esc}",i](around:50000,{dest_lat},{dest_lon});')
            partes_query.append(f'way["name"~"{pk_esc}",i](around:50000,{dest_lat},{dest_lon});')

        overpass_query = f"""
        [out:json][timeout:10];
        (
          {"".join(partes_query)}
        );
        out center 120;
        """
        for url_ov in (
            "https://overpass.kumi.systems/api/interpreter",
            "https://overpass-api.de/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
        ):
            try:
                r_osm = requests.post(
                    url_ov,
                    data={"data": overpass_query},
                    headers=headers_nav,
                    timeout=8,
                )
                if r_osm.status_code == 200 and "elements" in r_osm.text:
                    elementos = r_osm.json().get("elements") or []
                    achou_ov = False
                    for el in elementos:
                        tags = el.get("tags") or {}
                        nome = (tags.get("name") or "").strip()
                        raw_tel = " ; ".join(
                            str(tags.get(k) or "")
                            for k in (
                                "contact:whatsapp",
                                "whatsapp",
                                "contact:mobile",
                                "mobile",
                                "contact:phone",
                                "phone",
                                "telephone",
                            )
                        )
                        contatos = _extrair_contatos_de_texto(raw_tel)
                        if nome and contatos:
                            achou_ov = True
                            rua = tags.get("addr:street") or ""
                            num = tags.get("addr:housenumber") or ""
                            bairro_osm = tags.get("addr:suburb") or ""
                            end_partes = [p for p in [rua, num, bairro_osm, f"{cidade_limpa}-{uf_limpa}"] if p]
                            for full_55, tel_fmt, tipo_linha in contatos[:2]:
                                achados.append({
                                    "nome": nome,
                                    "whatsapp_full": full_55,
                                    "whatsapp_fmt": tel_fmt,
                                    "tipo_linha": tipo_linha,
                                    "endereco": ", ".join(end_partes),
                                    "fonte": "OpenStreetMap",
                                    "link": "",
                                })
                    if achou_ov:
                        fontes.append("Overpass OSM")
                    else:
                        diagnostico.append(f"Overpass {len(elementos)} itens sem tel")
                    break
            except Exception as e:
                diagnostico.append(f"Overpass erro: {type(e).__name__}")
                continue
    else:
        diagnostico.append("Sem coords destino")

    try:
        r_cnpj = requests.get(
            "https://publica.cnpj.ws/cnpj",
            params={"razao_social": ramo_limpo, "municipio": cidade_limpa, "uf": uf_limpa},
            headers=headers_nav,
            timeout=7,
        )
        if r_cnpj.status_code == 200:
            dados_c = r_cnpj.json()
            lista_c = dados_c if isinstance(dados_c, list) else (dados_c.get("data") or [])
            achou_c = False
            for emp in lista_c[:40]:
                nome_emp = (emp.get("nome_fantasia") or emp.get("razao_social") or "").strip()
                ddd1 = str(emp.get("ddd_telefone_1") or emp.get("ddd1") or "").strip()
                tel1 = str(emp.get("telefone_1") or emp.get("telefone1") or "").strip()
                ddd2 = str(emp.get("ddd_telefone_2") or emp.get("ddd2") or "").strip()
                tel2 = str(emp.get("telefone_2") or emp.get("telefone2") or "").strip()
                contatos = _extrair_contatos_de_texto(f"{ddd1}{tel1} ; {ddd2}{tel2}")
                if nome_emp and contatos:
                    achou_c = True
                    for full_55, tel_fmt, tipo_linha in contatos[:2]:
                        achados.append({
                            "nome": nome_emp,
                            "whatsapp_full": full_55,
                            "whatsapp_fmt": tel_fmt,
                            "tipo_linha": tipo_linha,
                            "endereco": f"{cidade_limpa} - {uf_limpa}",
                            "fonte": "Base CNPJ",
                            "link": "",
                        })
            if achou_c:
                fontes.append("Base CNPJ")
            else:
                diagnostico.append(f"CNPJ {len(lista_c)} itens sem tel")
        else:
            diagnostico.append(f"CNPJ HTTP {r_cnpj.status_code}")
    except Exception as e:
        diagnostico.append(f"CNPJ erro: {type(e).__name__}")

    return achados, list(dict.fromkeys(fontes)), list(dict.fromkeys(diagnostico))


def buscar_empresas_whatsapp(ramo: str, cidade: str, uf: str) -> tuple[list[dict], list[str], list[str]]:
    ramo_limpo = (ramo or "").strip()
    cidade_limpa, uf_limpa, _ = _resolver_cidade_e_uf(cidade or "Piracicaba", uf)
    cidade_limpa = cidade_limpa or "Piracicaba"
    ramo_sem_acento = normalizar_texto(ramo_limpo)
    chave_cache = f"v5|{ramo_sem_acento}|{normalizar_texto(cidade_limpa)}|{uf_limpa}"
    if chave_cache in CACHE_PROSPECCAO:
        return json.loads(json.dumps(CACHE_PROSPECCAO[chave_cache])), ["Cache da sessão"], []

    fontes_usadas: list[str] = []
    candidatos: list[dict] = []
    diagnosticos: list[str] = []
    dest_lat, dest_lon, _ = _geocodificar_cidade_internet(cidade_limpa, uf_limpa, "")

    headers_nav = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }

    if HAS_REQUESTS and requests:
        if SERPER_API_KEY:
            try:
                r_serp = requests.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"},
                    json={"q": f"{ramo_limpo} {cidade_limpa} {uf_limpa} telefone whatsapp", "gl": "br", "hl": "pt-br", "num": 25},
                    timeout=7,
                )
                if r_serp.status_code == 200:
                    fontes_usadas.append("Google (Serper)")
                    for item in (r_serp.json().get("organic") or []):
                        titulo = _limpar_titulo_resultado(item.get("title") or "", ramo_limpo, cidade_limpa)
                        snippet = item.get("snippet") or ""
                        link = item.get("link") or ""
                        contatos = _extrair_contatos_de_texto(f"{titulo} {snippet} {link}")
                        for full_55, tel_fmt, tipo_linha in contatos[:2]:
                            candidatos.append({
                                "nome": titulo,
                                "whatsapp_full": full_55,
                                "whatsapp_fmt": tel_fmt,
                                "tipo_linha": tipo_linha,
                                "endereco": f"{cidade_limpa} - {uf_limpa}",
                                "fonte": "Google",
                                "link": link,
                            })
            except Exception as e:
                diagnosticos.append(f"Serper erro: {type(e).__name__}")

        if GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX:
            try:
                r_g = requests.get(
                    "https://www.googleapis.com/customsearch/v1",
                    params={
                        "key": GOOGLE_CSE_API_KEY,
                        "cx": GOOGLE_CSE_CX,
                        "q": f"{ramo_limpo} {cidade_limpa} {uf_limpa} telefone whatsapp",
                        "num": 10,
                        "hl": "pt-BR",
                    },
                    headers=headers_nav,
                    timeout=7,
                )
                if r_g.status_code == 200:
                    fontes_usadas.append("Google Custom Search")
                    for item in (r_g.json().get("items") or []):
                        titulo = _limpar_titulo_resultado(item.get("title") or "", ramo_limpo, cidade_limpa)
                        snippet = item.get("snippet") or ""
                        link = item.get("link") or ""
                        contatos = _extrair_contatos_de_texto(f"{titulo} {snippet} {link}")
                        for full_55, tel_fmt, tipo_linha in contatos[:2]:
                            candidatos.append({
                                "nome": titulo,
                                "whatsapp_full": full_55,
                                "whatsapp_fmt": tel_fmt,
                                "tipo_linha": tipo_linha,
                                "endereco": f"{cidade_limpa} - {uf_limpa}",
                                "fonte": "Google",
                                "link": link,
                            })
            except Exception as e:
                diagnosticos.append(f"CSE erro: {type(e).__name__}")

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_gem = pool.submit(_buscar_via_gemini_search, ramo_limpo, cidade_limpa, uf_limpa)
        f_osm = pool.submit(
            _buscar_osm_e_cnpj,
            ramo_limpo,
            ramo_sem_acento,
            cidade_limpa,
            uf_limpa,
            dest_lat,
            dest_lon,
            headers_nav,
        )
        f_web = pool.submit(
            _buscar_web_aberta_sem_chave,
            ramo_limpo,
            cidade_limpa,
            uf_limpa,
            headers_nav,
        )

        for fut in as_completed([f_gem, f_osm, f_web]):
            try:
                itens_f, fontes_f, diag_f = fut.result(timeout=15)
                candidatos.extend(itens_f)
                fontes_usadas.extend(fontes_f)
                diagnosticos.extend(diag_f)
            except Exception as e:
                diagnosticos.append(f"Thread erro: {type(e).__name__}")

    unicos: list[dict] = []
    vistos: set[str] = set()
    for item in candidatos:
        if item.get("whatsapp_full") in MEUS_NUMEROS_IGNORAR:
            continue
        chave_dup = f"{item['whatsapp_full']}|{normalizar_texto(item['nome'])}"
        if chave_dup not in vistos:
            vistos.add(chave_dup)
            unicos.append(item)

    if unicos:
        CACHE_PROSPECCAO[chave_cache] = json.loads(json.dumps(unicos))

    return unicos, list(dict.fromkeys(fontes_usadas)), list(dict.fromkeys(diagnosticos))


# ==============================================================================
# SUBPÁGINA DE CONTATOS QUALIFICADOS DO ESTADO DE SÃO PAULO (INVESTIGAÇÃO)
# ==============================================================================


def _eh_contato_sp_valido(cidade: str, uf: str, telefone_raw: str) -> bool:
    uf_limpa = normalizar_uf(uf or "SP")
    if uf_limpa != "SP":
        return False
    norm = _normalizar_whatsapp_br(telefone_raw or "")
    if not norm or norm[0] in MEUS_NUMEROS_IGNORAR:
        return False
    ddd = norm[0][2:4]
    return ddd in DDDS_SAO_PAULO


def carregar_contatos_sp() -> list[dict]:
    os.makedirs(PASTA_DADOS, exist_ok=True)
    if not os.path.exists(ARQUIVO_CONTATOS_SP):
        with ESTADO_LOCK:
            with open(ARQUIVO_CONTATOS_SP, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)
        return []

    with ESTADO_LOCK:
        try:
            with open(ARQUIVO_CONTATOS_SP, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, list):
                    return [
                        item for item in dados
                        if (item.get("whatsapp_full") or "") not in MEUS_NUMEROS_IGNORAR
                    ]
        except Exception:
            pass
    return []


def salvar_contatos_sp(contatos: list[dict]) -> None:
    os.makedirs(PASTA_DADOS, exist_ok=True)
    limpos = [
        item for item in (contatos or [])
        if (item.get("whatsapp_full") or "") not in MEUS_NUMEROS_IGNORAR
    ]
    with ESTADO_LOCK:
        with open(ARQUIVO_CONTATOS_SP, "w", encoding="utf-8") as f:
            json.dump(limpos, f, ensure_ascii=False, indent=2)


def adicionar_contato_sp(
    nome: str,
    criterio: str,
    cidade: str,
    telefone: str,
    email: str = "",
    observacao: str = "",
    status: str = "Novo",
) -> tuple[bool, str]:
    nome_limpo = (nome or "").strip()
    cidade_limpa = (cidade or "Piracicaba").strip() or "Piracicaba"
    criterio_limpo = criterio if criterio in CRITERIOS_SP_INVESTIGACAO else "advocacia_familia"
    norm = _normalizar_whatsapp_br(telefone or "")

    if not nome_limpo:
        return False, "Informe o nome do escritório, empresa ou contato."
    if not norm or norm[0] in MEUS_NUMEROS_IGNORAR:
        return False, "Informe um telefone de contato válido (seu número próprio não entra na lista)."
    if norm[0][2:4] not in DDDS_SAO_PAULO:
        return False, "Informe um telefone válido com DDD de São Paulo (11 a 19)."

    full_55, tel_fmt, _ = norm
    contatos = carregar_contatos_sp()
    chave_nova = f"{full_55}|{normalizar_texto(nome_limpo)}"
    for item in contatos:
        chave_ex = f"{item.get('whatsapp_full','')}|{normalizar_texto(item.get('nome',''))}"
        if chave_ex == chave_nova:
            return False, "Este contato já consta na base de São Paulo."

    novo_item = {
        "id": secrets.token_hex(5),
        "nome": nome_limpo[:120],
        "criterio": criterio_limpo,
        "cidade": cidade_limpa[:80],
        "uf": "SP",
        "telefone": tel_fmt,
        "whatsapp_full": full_55,
        "email": (email or "").strip()[:100],
        "observacao": (observacao or "").strip()[:220],
        "status": status if status in ("Novo", "Contatado", "Em Negociação", "Convertido") else "Novo",
        "criado_em": agora_br().strftime("%d/%m/%Y %H:%M"),
    }
    contatos.insert(0, novo_item)
    salvar_contatos_sp(contatos)
    return True, f"Contato '{novo_item['nome']}' adicionado em {cidade_limpa} - SP."


def importar_contatos_sp_da_web(cidade: str, criterio: str) -> tuple[int, str]:
    cidade_limpa = (cidade or "Piracicaba").strip() or "Piracicaba"
    criterio_limpo = criterio if criterio in CRITERIOS_SP_INVESTIGACAO else "advocacia_familia"
    info_crit = CRITERIOS_SP_INVESTIGACAO[criterio_limpo]
    termos = info_crit.get("termos_busca") or ["escritorio de advocacia"]

    todos_brutos: list[dict] = []
    todas_fontes: list[str] = []
    todos_diag: list[str] = []

    with ThreadPoolExecutor(max_workers=len(termos)) as pool:
        futuros = [
            pool.submit(buscar_empresas_whatsapp, termo, cidade_limpa, "SP")
            for termo in termos
        ]
        for fut in as_completed(futuros):
            try:
                brutos_t, fontes_t, diag_t = fut.result(timeout=20)
                todos_brutos.extend(brutos_t)
                todas_fontes.extend(fontes_t)
                todos_diag.extend(diag_t)
            except Exception as e:
                todos_diag.append(f"Busca erro: {type(e).__name__}")

    adicionados = 0
    for b in todos_brutos:
        tel_raw = b.get("whatsapp_fmt") or b.get("whatsapp_full") or ""
        norm = _normalizar_whatsapp_br(tel_raw)
        if not norm or norm[0] in MEUS_NUMEROS_IGNORAR:
            continue
        if norm[0][2:4] not in DDDS_SAO_PAULO:
            continue
        ok, _ = adicionar_contato_sp(
            nome=b.get("nome") or "",
            criterio=criterio_limpo,
            cidade=cidade_limpa,
            telefone=tel_raw,
            email="",
            observacao=f"Fonte: {b.get('fonte') or 'Multi-fonte'}",
            status="Novo",
        )
        if ok:
            adicionados += 1

    fontes_unicas = list(dict.fromkeys(todas_fontes))
    diag_unicos = list(dict.fromkeys(todos_diag))
    fontes_txt = ", ".join(fontes_unicas) if fontes_unicas else "nenhuma fonte respondeu"

    if adicionados > 0:
        return adicionados, f"{adicionados} contato(s) novo(s) importado(s) para {cidade_limpa} - SP. Fontes ativas: {fontes_txt}."

    aviso_chave = ""
    if not GEMINI_API_KEY and not SERPER_API_KEY and not GOOGLE_CSE_API_KEY:
        aviso_chave = " Configure GEMINI_API_KEY ou SERPER_API_KEY nas variáveis do Railway para habilitar pesquisa Google completa."
    diag_txt = f" ({' | '.join(diag_unicos[:4])})" if diag_unicos else ""
    return 0, f"0 novos contatos em {cidade_limpa} - SP. Fontes consultadas: {fontes_txt}{diag_txt}.{aviso_chave}"


# ==============================================================================
# PIX, AUTH, ROTAS, CALCULADORA E PDFS
# ==============================================================================


def _tlv(tag: str, valor: str) -> str:
    return f"{tag}{len(valor):02d}{valor}"


def _crc16_ccitt(payload_sem_crc: str) -> str:
    crc = 0xFFFF
    polinomio = 0x1021
    for b in payload_sem_crc.encode("utf-8"):
        crc ^= b << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ polinomio) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def gerar_codigo_pix_copia_cola(valor: float, txid: str = "***") -> str:
    chave_limpa = re.sub(r"[^\d+]", "", (CHAVE_PIX_PAGAMENTO or "").strip())
    if chave_limpa.isdigit() and len(chave_limpa) == 11:
        chave_limpa = f"+55{chave_limpa}"
    elif chave_limpa.isdigit() and len(chave_limpa) == 13 and chave_limpa.startswith("55"):
        chave_limpa = f"+{chave_limpa}"

    nome = unicodedata.normalize("NFD", RECEBEDOR_PIX_NOME)
    nome = "".join(ch for ch in nome if unicodedata.category(ch) != "Mn")[:25].strip() or "ROBERT MOISES"
    cidade = unicodedata.normalize("NFD", RECEBEDOR_PIX_CIDADE)
    cidade = "".join(ch for ch in cidade if unicodedata.category(ch) != "Mn")[:15].strip() or "PIRACICABA"

    txid_final = "***" if not txid or txid == "***" else re.sub(r"[^A-Za-z0-9*]", "", txid)[:25] or "***"

    gui = _tlv("00", "br.gov.bcb.pix")
    chave_tlv = _tlv("01", chave_limpa)
    merchant_account_info = _tlv("26", gui + chave_tlv)

    valor_str = f"{max(0.01, float(valor)):.2f}"
    add_data = _tlv("05", txid_final)

    parcial = (
        _tlv("00", "01")
        + merchant_account_info
        + _tlv("52", "0000")
        + _tlv("53", "986")
        + _tlv("54", valor_str)
        + _tlv("58", "BR")
        + _tlv("59", nome)
        + _tlv("60", cidade)
        + _tlv("62", add_data)
        + "6304"
    )
    return parcial + _crc16_ccitt(parcial)


def _gerar_token_admin(usuario: str) -> str:
    sig = hmac.new(CHAVE_SESSAO, usuario.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{usuario}:{sig}"


def _token_admin_valido(token: str) -> bool:
    if not token or ":" not in token:
        return False
    u, s = token.split(":", 1)
    esperado = hmac.new(CHAVE_SESSAO, u.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(u, USUARIO_ADMIN) and hmac.compare_digest(s, esperado)


def admin_autenticado() -> bool:
    raw_cookie = request.cookies.get(NOME_COOKIE_ADMIN, "")
    return _token_admin_valido(raw_cookie)


def exigir_admin(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not admin_autenticado():
            return redirect(url_for("login_admin", next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def periculosidade_por_cidade(cidade: str) -> Decimal:
    return PERICULOSIDADE_PIRACICABA_DIA if normalizar_texto(cidade) == "piracicaba" else PERICULOSIDADE_OUTRA_CIDADE_DIA


def buscar_combustivel_sp() -> tuple[Decimal, str]:
    if HAS_REQUESTS and requests:
        try:
            resp = requests.get(
                "https://precos.petrobras.com.br/selecao-de-estados-gasolina",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=6,
            )
            if resp.status_code == 200:
                match = re.search(r"São Paulo.*?R\$\s*(\d+[,\.]\d{2})", resp.text, re.DOTALL | re.IGNORECASE)
                if match:
                    return Decimal(match.group(1).replace(",", ".")), "Petrobras / ANP (SP)"
        except Exception:
            pass
    return PRECO_COMBUSTIVEL_PADRAO, "Referência ANP Piracicaba/SP"


def buscar_passagem_referencia(cidade: str, uf: str) -> tuple[Decimal, str]:
    uf_limpa = normalizar_uf(uf)
    if uf_limpa == "SP":
        return Decimal("0.00"), "Isento (Estado de SP)"
    if HAS_REQUESTS and requests:
        try:
            consulta = f"passagem aerea ida e volta {cidade} {uf_limpa} preco reais"
            resp = requests.get(
                "https://duckduckgo.com/html/",
                params={"q": consulta},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=6,
            )
            if resp.status_code == 200:
                valores = re.findall(r"R\$\s*(\d{3,4}(?:[.,]\d{2})?)", resp.text)
                nums = []
                for v in valores:
                    try:
                        n = Decimal(v.replace(".", "").replace(",", "."))
                        if Decimal("350.00") <= n <= Decimal("5500.00"):
                            nums.append(n)
                    except Exception:
                        continue
                if nums:
                    media = sum(nums[:3]) / Decimal(str(len(nums[:3])))
                    return _arredondar_centavos(media), f"Pesquisa Web ({cidade}-{uf_limpa})"
        except Exception:
            pass
    return PASSAGENS_REFERENCIA_SP.get(uf_limpa, Decimal("1350.00")), f"Tabela de referência SP->{uf_limpa}"


def _consultar_pedagios_web(cidade: str, uf: str) -> tuple[Decimal | None, str]:
    if not (HAS_REQUESTS and requests):
        return None, ""
    try:
        q = f"valor pedagio Piracicaba para {cidade} {uf} reais"
        resp = requests.get(
            "https://duckduckgo.com/html/",
            params={"q": q},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6,
        )
        if resp.status_code == 200:
            vals = re.findall(r"R\$\s*(\d{1,3}[,\.]\d{2})", resp.text)
            validos = []
            for v in vals:
                try:
                    n = Decimal(v.replace(".", "").replace(",", "."))
                    if Decimal("4.00") <= n <= Decimal("180.00"):
                        validos.append(n)
                except Exception:
                    continue
            if validos:
                return _arredondar_centavos(validos[0]), "Pesquisa Web Pedágios"
    except Exception:
        pass
    return None, ""


def _geocodificar_cidade_internet(cidade: str, uf: str, bairro: str) -> tuple[float | None, float | None, str]:
    cidade_resolvida, uf_resolvida, era_nome_estado = _resolver_cidade_e_uf(cidade, uf)
    cidade_norm = normalizar_texto(cidade_resolvida)
    bairro_norm = normalizar_texto(bairro)

    if cidade_norm == "piracicaba" and bairro_norm:
        termos = [
            f"{bairro.strip()}, Piracicaba, {uf_resolvida}, Brasil",
            f"Bairro {bairro.strip()}, Piracicaba, {uf_resolvida}, Brasil",
        ]
    else:
        termos = [
            f"{cidade_resolvida}, {uf_resolvida}, Brasil",
            f"{cidade_resolvida}, Brasil",
        ]

    headers_req = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AIC-Sistema/2.7",
        "Accept": "application/json",
    }

    if HAS_REQUESTS and requests:
        for termo in termos:
            try:
                r_ph = requests.get(
                    "https://photon.komoot.io/api/",
                    params={"q": termo, "limit": 4, "lang": "pt"},
                    headers=headers_req,
                    timeout=6,
                )
                if r_ph.status_code == 200:
                    for ft in (r_ph.json().get("features") or []):
                        props = ft.get("properties") or {}
                        pais = normalizar_texto(props.get("country") or "")
                        if not pais or "brasil" in pais or "brazil" in pais:
                            coords = (ft.get("geometry") or {}).get("coordinates") or []
                            if len(coords) >= 2:
                                rotulo = f"Capital ref. {uf_resolvida} (Photon)" if era_nome_estado else "Photon / OSM"
                                return float(coords[1]), float(coords[0]), rotulo
            except Exception:
                pass

            try:
                r_nom = requests.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": termo, "format": "json", "limit": 1, "countrycodes": "br"},
                    headers={"User-Agent": "AIC_Investigacao_Piracicaba_App/2.7 (charlie.investigacaosp@gmail.com)"},
                    timeout=6,
                )
                if r_nom.status_code == 200:
                    dados_geo = r_nom.json()
                    if dados_geo:
                        rotulo = f"Capital ref. {uf_resolvida} (Nominatim)" if era_nome_estado else "Nominatim / OSM"
                        return float(dados_geo[0]["lat"]), float(dados_geo[0]["lon"]), rotulo
            except Exception:
                continue

    if cidade_norm == "piracicaba" and bairro_norm:
        if bairro_norm in BAIRROS_PIRACICABA_COORDS:
            lat, lon = BAIRROS_PIRACICABA_COORDS[bairro_norm]
            return lat, lon, "Base Bairros Piracicaba"
        for chave_b, (lat, lon) in BAIRROS_PIRACICABA_COORDS.items():
            if chave_b in bairro_norm or bairro_norm in chave_b:
                return lat, lon, "Base Bairros Piracicaba"

    if cidade_norm in COORDS_CIDADES_REFERENCIA:
        lat, lon = COORDS_CIDADES_REFERENCIA[cidade_norm]
        return lat, lon, "Base Municipal SP"

    if uf_resolvida in CAPITAIS_UF:
        _, lat_cap, lon_cap = CAPITAIS_UF[uf_resolvida]
        return lat_cap, lon_cap, f"Referência Estadual ({uf_resolvida})"

    return None, None, "Sem coordenadas"


def estimar_rota_e_pedagios(cidade: str, uf: str, bairro: str) -> dict:
    cidade_limpa, uf_limpa, _ = _resolver_cidade_e_uf(cidade, uf)
    bairro_limpo = (bairro or "").strip()
    cidade_norm = normalizar_texto(cidade_limpa)

    if not cidade_limpa:
        return {
            "km_ida": Decimal("0.0"),
            "qtd_pedagios": 0,
            "valor_pedagio_un": Decimal("0.00"),
            "pedagio_ida_volta": Decimal("0.00"),
            "rota_coords": [],
            "pracas": [],
            "fonte_rota": "Sem destino",
        }

    if cidade_norm == "piracicaba" and not bairro_limpo:
        return {
            "km_ida": Decimal("0.0"),
            "qtd_pedagios": 0,
            "valor_pedagio_un": Decimal("0.00"),
            "pedagio_ida_volta": Decimal("0.00"),
            "rota_coords": [],
            "pracas": [],
            "fonte_rota": "Base local Piracicaba (sem bairro)",
        }

    chave_cache = f"{cidade_norm}|{uf_limpa}|{normalizar_texto(bairro_limpo)}"
    if chave_cache in CACHE_ROTAS:
        return CACHE_ROTAS[chave_cache]

    dest_lat, dest_lon, fonte_geo = _geocodificar_cidade_internet(cidade_limpa, uf_limpa, bairro_limpo)

    km_ida = Decimal("0.0")
    rota_coords: list[list[float]] = []
    fonte_rota = fonte_geo

    if dest_lat is not None and dest_lon is not None:
        if HAS_REQUESTS and requests:
            try:
                osrm_url = (
                    f"https://router.project-osrm.org/route/v1/driving/"
                    f"{BASE_LON},{BASE_LAT};{dest_lon},{dest_lat}"
                    f"?overview=full&geometries=geojson"
                )
                r_rota = requests.get(
                    osrm_url,
                    headers={"User-Agent": "Mozilla/5.0 AIC-Sistema/2.7"},
                    timeout=6,
                )
                dados_rota = r_rota.json()
                if dados_rota.get("code") == "Ok" and dados_rota.get("routes"):
                    rota = dados_rota["routes"][0]
                    km_ida = Decimal(str(round(float(rota["distance"]) / 1000.0, 1)))
                    coords_lon_lat = rota.get("geometry", {}).get("coordinates", [])
                    rota_coords = [[c[1], c[0]] for c in coords_lon_lat[::2]]
                    fonte_rota = f"OSRM + {fonte_geo}"
            except Exception:
                pass

        if km_ida <= Decimal("0.0"):
            dist_reta = distancia_km(BASE_LAT, BASE_LON, dest_lat, dest_lon)
            if dist_reta > 0.05:
                km_ida = Decimal(str(round(dist_reta * 1.28, 1)))
                rota_coords = [[BASE_LAT, BASE_LON], [dest_lat, dest_lon]]
                fonte_rota = f"Cálculo Rodoviário + {fonte_geo}"
            elif cidade_norm == "piracicaba" and bairro_limpo:
                km_ida = Decimal("2.0")
                rota_coords = [[BASE_LAT, BASE_LON], [dest_lat, dest_lon]]
                fonte_rota = f"Proximidade Base + {fonte_geo}"

    pracas_detectadas: list[str] = []
    if cidade_norm != "piracicaba" and km_ida > Decimal("12.0") and rota_coords:
        for nome_praca, plat, plon, tarifa in PRACAS_PEDAGIO_SP:
            menor_dist = min(distancia_km(plat, plon, rlat, rlon) for rlat, rlon in rota_coords)
            if menor_dist <= 9.0:
                pracas_detectadas.append(f"{nome_praca} (R$ {tarifa:.2f})")

    if pracas_detectadas:
        tarifas = [Decimal(re.search(r"R\$\s*([0-9.]+)", p).group(1)) for p in pracas_detectadas]
        qtd_pedagios = len(tarifas)
        valor_pedagio_un = _arredondar_centavos(sum(tarifas, Decimal("0.00")) / Decimal(str(qtd_pedagios)))
        pedagio_ida_volta = _arredondar_centavos(sum(tarifas, Decimal("0.00")) * Decimal("2.00"))
    elif cidade_norm != "piracicaba" and km_ida > Decimal("12.0"):
        ped_web, fonte_ped = _consultar_pedagios_web(cidade_limpa, uf_limpa)
        if ped_web is not None:
            qtd_pedagios = 1
            valor_pedagio_un = ped_web
            pedagio_ida_volta = _arredondar_centavos(ped_web * Decimal("2.00"))
            pracas_detectadas.append(f"{fonte_ped} (R$ {ped_web:.2f} cada sentido)")
        elif km_ida >= Decimal("35.0"):
            qtd_pedagios = max(1, int(km_ida // Decimal("65.0")))
            valor_pedagio_un = Decimal("13.50")
            pedagio_ida_volta = _arredondar_centavos(Decimal(str(qtd_pedagios)) * valor_pedagio_un * Decimal("2.00"))
        else:
            qtd_pedagios = 0
            valor_pedagio_un = Decimal("0.00")
            pedagio_ida_volta = Decimal("0.00")
    else:
        qtd_pedagios = 0
        valor_pedagio_un = Decimal("0.00")
        pedagio_ida_volta = Decimal("0.00")

    res = {
        "km_ida": km_ida,
        "qtd_pedagios": qtd_pedagios,
        "valor_pedagio_un": valor_pedagio_un,
        "pedagio_ida_volta": pedagio_ida_volta,
        "rota_coords": rota_coords,
        "pracas": pracas_detectadas,
        "fonte_rota": fonte_rota,
    }
    if km_ida > Decimal("0.0"):
        CACHE_ROTAS[chave_cache] = res
    return res


def calcular_detalhado_admin(
    cidade: str = "Piracicaba",
    uf: str = "SP",
    bairro: str = "",
    prazo_raw: str = "20 dias corridos",
    modulo: str = "Investigação Social",
    dias_campo: int = 7,
    horas_dia: Decimal | None = None,
    distancia_ida_km: Decimal | None = None,
    consumo_km_l: Decimal | None = None,
    preco_combustivel: Decimal | None = None,
    pedagio_ida_volta: Decimal | None = None,
    passagem_aerea: Decimal | None = None,
    valor_diaria_hotel: Decimal | None = None,
    valor_hora_custom: Decimal | None = None,
    periculosidade_dia_custom: Decimal | None = None,
    almoco_dia_custom: Decimal | None = None,
    modo_arredondamento: str = "dezena",
    usou_valores_padrao: bool = True,
) -> dict:
    modulo_limpo = modulo if modulo in MODULOS else "Investigação Social"
    cidade_limpa, uf_limpa, _ = _resolver_cidade_e_uf(cidade or "Piracicaba", uf)
    cidade_limpa = cidade_limpa or "Piracicaba"
    bairro_limpo = (bairro or "").strip()
    cidade_norm = normalizar_texto(cidade_limpa)
    prazo_txt = formatar_prazo_dias(prazo_raw)
    dias_prazo = extrair_dias_corridos(prazo_txt)

    if eh_servico_sem_campo(modulo_limpo):
        total_fixo = Decimal("500.00")
        sinal_50 = _arredondar_centavos(total_fixo * Decimal("0.50"))
        restante_50 = _arredondar_centavos(total_fixo - sinal_50)
        return {
            "modulo": modulo_limpo,
            "sem_campo": True,
            "cidade": cidade_limpa,
            "uf": uf_limpa,
            "bairro": bairro_limpo,
            "local": "Atendimento digital / sem deslocamento de campo",
            "prazo_dias": "48 horas",
            "dias_prazo": 2,
            "dias_campo": 0,
            "fora_de_sp": uf_limpa != "SP",
            "horas_dia": Decimal("0.0"),
            "horas_totais": Decimal("0.0"),
            "valor_diaria_tecnica": Decimal("0.00"),
            "valor_hora_aplicado": Decimal("0.00"),
            "custo_honorarios": Decimal("0.00"),
            "periculosidade_dia": Decimal("0.00"),
            "custo_periculosidade": Decimal("0.00"),
            "distancia_ida_km": Decimal("0.0"),
            "distancia_indefinida": True,
            "distancia_total_km": Decimal("0.0"),
            "consumo_km_l": _dec(consumo_km_l if consumo_km_l is not None else CONSUMO_VEICULO_KM_L),
            "litros_estimados": Decimal("0.00"),
            "preco_combustivel": _dec(preco_combustivel if preco_combustivel is not None else PRECO_COMBUSTIVEL_PADRAO),
            "custo_combustivel": Decimal("0.00"),
            "pedagio_ida_volta": Decimal("0.00"),
            "custo_pedagios": Decimal("0.00"),
            "precisa_hotel": False,
            "diarias_hotel_qtd": 0,
            "valor_diaria_hotel": _dec(valor_diaria_hotel if valor_diaria_hotel is not None else VALOR_DIARIA_HOTEL),
            "custo_hospedagem": Decimal("0.00"),
            "custo_passagem_aerea": Decimal("0.00"),
            "almoco_dia": Decimal("0.00"),
            "custo_alimentacao": Decimal("0.00"),
            "modo_viagem": "Sem deslocamento de campo",
            "total_bruto": total_fixo,
            "total_comercial": total_fixo,
            "sinal_50": sinal_50,
            "restante_50": restante_50,
            "investimento_fmt": formatar_brl(total_fixo),
            "pagamento_fmt": f"50% na contratação ({formatar_brl(sinal_50)}) + 50% na entrega ({formatar_brl(restante_50)})",
            "pracas": [],
            "fonte_rota": "Sem campo",
        }

    rota = estimar_rota_e_pedagios(cidade_limpa, uf_limpa, bairro_limpo)
    preco_comb_auto, _ = buscar_combustivel_sp()
    passagem_auto, _ = buscar_passagem_referencia(cidade_limpa, uf_limpa)

    fora_de_sp = bool(uf_limpa) and uf_limpa != "SP"
    dias = max(1, int(dias_campo or 7))
    dias_dec = Decimal(str(dias))

    h_dia = _dec(horas_dia) if horas_dia is not None else HORAS_POR_DIA_CAMPO
    valor_hora_regra = valor_hora_por_modulo_e_local(modulo_limpo, cidade_limpa, uf_limpa)
    if valor_hora_custom is not None and not usou_valores_padrao:
        valor_hora = _dec(valor_hora_custom)
    else:
        valor_hora = valor_hora_regra

    valor_diaria_tecnica = _arredondar_centavos(h_dia * valor_hora)
    horas_totais = h_dia * dias_dec
    custo_honorarios = _arredondar_centavos(valor_diaria_tecnica * dias_dec)

    peric_dia = (
        _dec(periculosidade_dia_custom)
        if periculosidade_dia_custom is not None
        else periculosidade_por_cidade(cidade_limpa)
    )
    custo_periculosidade = _arredondar_centavos(dias_dec * peric_dia)

    dist_ida = _dec(distancia_ida_km) if distancia_ida_km is not None else _dec(rota.get("km_ida") or Decimal("0.0"))
    consumo = _dec(consumo_km_l) if consumo_km_l is not None and _dec(consumo_km_l) > Decimal("0") else CONSUMO_VEICULO_KM_L
    preco_comb = _dec(preco_combustivel) if preco_combustivel is not None else preco_comb_auto
    pedagio_iv = _dec(pedagio_ida_volta) if pedagio_ida_volta is not None else _dec(rota.get("pedagio_ida_volta") or Decimal("0.00"))

    distancia_indefinida = cidade_norm == "piracicaba" and not bairro_limpo and dist_ida <= Decimal("0.0")
    precisa_hotel = dist_ida > GATILHO_DISTANCIA_HOTEL_KM
    diaria_hotel_val = Decimal("160.00") if precisa_hotel else _dec(
        valor_diaria_hotel if valor_diaria_hotel is not None else VALOR_DIARIA_HOTEL
    )

    if precisa_hotel:
        dist_total_km = dist_ida * Decimal("2.0")
        custo_pedagios = _arredondar_centavos(pedagio_iv)
        diarias_hotel_qtd = dias
        custo_hospedagem = _arredondar_centavos(Decimal(str(diarias_hotel_qtd)) * diaria_hotel_val)
        modo_viagem = f"Permanência na cidade por {dias} dia(s) (>100 km: hotel R$ 160/dia, 1x ida e volta)"
    else:
        dist_total_km = (dist_ida * Decimal("2.0")) * dias_dec
        custo_pedagios = _arredondar_centavos(pedagio_iv * dias_dec)
        diarias_hotel_qtd = 0
        custo_hospedagem = Decimal("0.00")
        modo_viagem = f"Deslocamento diário ({dias}x ida e volta — ≤ 100 km)"

    if distancia_indefinida:
        litros_estimados = Decimal("0.00")
        custo_combustivel = Decimal("0.00")
    else:
        litros_estimados = _arredondar_centavos(dist_total_km / consumo) if dist_total_km > Decimal("0.0") else Decimal("0.00")
        custo_combustivel = _arredondar_centavos(litros_estimados * preco_comb)

    passagem_val = _dec(passagem_aerea) if passagem_aerea is not None else passagem_auto
    custo_passagem_aerea = _arredondar_centavos(passagem_val) if fora_de_sp else Decimal("0.00")

    alm_dia = _dec(almoco_dia_custom) if almoco_dia_custom is not None else ALMOCO_DIA
    custo_alimentacao = _arredondar_centavos(dias_dec * alm_dia)

    total_bruto = _arredondar_centavos(
        custo_honorarios
        + custo_periculosidade
        + custo_combustivel
        + custo_pedagios
        + custo_hospedagem
        + custo_passagem_aerea
        + custo_alimentacao
    )
    total_comercial = arredondar_comercial(total_bruto, modo_arredondamento)
    sinal_50 = _arredondar_centavos(total_comercial * Decimal("0.50"))
    restante_50 = _arredondar_centavos(total_comercial - sinal_50)

    local_exibicao = f"{cidade_limpa} - {uf_limpa} (Base operacional: {ORIGEM_ORCAMENTO_LABEL})"
    if cidade_norm == "piracicaba" and bairro_limpo:
        local_exibicao = f"{cidade_limpa} - {uf_limpa} / {bairro_limpo} (Base operacional: {ORIGEM_ORCAMENTO_LABEL})"

    return {
        "modulo": modulo_limpo,
        "sem_campo": False,
        "cidade": cidade_limpa,
        "uf": uf_limpa,
        "bairro": bairro_limpo,
        "local": local_exibicao,
        "prazo_dias": prazo_txt,
        "dias_prazo": dias_prazo,
        "dias_campo": dias,
        "fora_de_sp": fora_de_sp,
        "horas_dia": h_dia,
        "horas_totais": horas_totais,
        "valor_diaria_tecnica": valor_diaria_tecnica,
        "valor_hora_aplicado": valor_hora,
        "custo_honorarios": custo_honorarios,
        "periculosidade_dia": peric_dia,
        "custo_periculosidade": custo_periculosidade,
        "distancia_ida_km": dist_ida,
        "distancia_indefinida": distancia_indefinida,
        "distancia_total_km": dist_total_km,
        "consumo_km_l": consumo,
        "litros_estimados": litros_estimados,
        "preco_combustivel": preco_comb,
        "custo_combustivel": custo_combustivel,
        "pedagio_ida_volta": pedagio_iv,
        "custo_pedagios": custo_pedagios,
        "precisa_hotel": precisa_hotel,
        "diarias_hotel_qtd": diarias_hotel_qtd,
        "valor_diaria_hotel": diaria_hotel_val,
        "custo_hospedagem": custo_hospedagem,
        "custo_passagem_aerea": custo_passagem_aerea,
        "almoco_dia": alm_dia,
        "custo_alimentacao": custo_alimentacao,
        "modo_viagem": modo_viagem,
        "total_bruto": total_bruto,
        "total_comercial": total_comercial,
        "sinal_50": sinal_50,
        "restante_50": restante_50,
        "investimento_fmt": formatar_brl(total_comercial),
        "pagamento_fmt": f"50% na contratação ({formatar_brl(sinal_50)}) + 50% na entrega do relatório ({formatar_brl(restante_50)})",
        "pracas": rota.get("pracas") or [],
        "fonte_rota": rota.get("fonte_rota") or "Internet (OSRM)",
    }


def calcular_orcamento_oculto(
    nome_razao: str,
    cidade: str,
    bairro: str,
    prazo_raw: str,
    modulo: str = "Investigação Social",
    uf: str = "SP",
    dias_campo: int = 7,
) -> dict:
    agora = agora_br()
    det = calcular_detalhado_admin(
        cidade=cidade,
        uf=uf,
        bairro=bairro,
        prazo_raw=prazo_raw,
        modulo=modulo,
        dias_campo=dias_campo,
    )
    sem_campo = det["sem_campo"]
    if sem_campo:
        incluso = [
            "Consulta e consolidação em fontes públicas e registros lícitos",
            "Sem necessidade de trabalho de campo",
            "Entrega do resultado em até 48 horas",
        ]
        operacao = f"{det['modulo']} (Sem trabalho de campo)"
    else:
        incluso = [
            "Equipe técnica especializada em campo (campana e monitoramento)",
            "Deslocamento operacional completo",
            "Recursos de captação de imagem e registros probatórios",
            "Relatório técnico circunstanciado ao final da operação",
            "Emissão de Nota Fiscal  (se necessário)",
        ]
        operacao = "Investigação e Monitoramento de Campo"

    valor_real = _arredondar_centavos(_dec(det["total_comercial"]))
    tem_desconto_30 = desconto_dezembro_ativo(det["modulo"], agora)

    if tem_desconto_30:
        valor_desconto = _arredondar_centavos(valor_real * Decimal("0.30"))
        valor_final = _arredondar_centavos(valor_real - valor_desconto)
    else:
        valor_desconto = Decimal("0.00")
        valor_final = valor_real

    sinal_50 = _arredondar_centavos(valor_final * Decimal("0.50"))
    restante_50 = _arredondar_centavos(valor_final - sinal_50)
    pagamento_fmt = f"50% na contratação ({formatar_brl(sinal_50)}) + 50% na entrega do relatório ({formatar_brl(restante_50)})"

    return {
        "cliente": (nome_razao or "").strip(),
        "modulo": det["modulo"],
        "operacao": operacao,
        "sem_campo": sem_campo,
        "cidade": det["cidade"],
        "uf": det["uf"],
        "bairro": det["bairro"],
        "local": det["local"],
        "prazo_dias": det["prazo_dias"],
        "dias_prazo": det["dias_prazo"],
        "horas_liberacao": det["dias_prazo"] * 24,
        "dias_campo": det["dias_campo"],
        "distancia_ida_km": float(det["distancia_ida_km"]),
        "pedagio_ida_volta": float(det["pedagio_ida_volta"]),
        "desconto_aplicado": tem_desconto_30,
        "percentual_desconto": 30 if tem_desconto_30 else 0,
        "valor_real_numerico": float(valor_real),
        "valor_real_fmt": formatar_brl(valor_real),
        "valor_desconto_numerico": float(valor_desconto),
        "valor_desconto_fmt": formatar_brl(valor_desconto),
        "valor_numerico": float(valor_final),
        "investimento": formatar_brl(valor_final),
        "sinal_50": float(sinal_50),
        "restante_50": float(restante_50),
        "pagamento": pagamento_fmt,
        "validade": "5 dias corridos",
        "incluso": incluso,
        "calculado_em": agora.strftime("%d/%m/%Y %H:%M"),
    }


def _carregar_estado_locked() -> dict:
    os.makedirs(PASTA_DADOS, exist_ok=True)
    os.makedirs(PASTA_CLIENTES, exist_ok=True)
    padrao = {"clientes": {}}
    if os.path.exists(ARQUIVO_ESTADO):
        try:
            with open(ARQUIVO_ESTADO, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, dict) and isinstance(dados.get("clientes"), dict):
                    return dados
        except Exception:
            pass
    return padrao


def _salvar_estado_locked(estado: dict) -> None:
    os.makedirs(PASTA_DADOS, exist_ok=True)
    os.makedirs(PASTA_CLIENTES, exist_ok=True)
    with open(ARQUIVO_ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)


def _garantir_pasta_cliente(cliente: dict) -> str:
    pasta_nome = cliente.get("pasta_nome") or slug_pasta_cliente(
        cliente.get("nome_razao") or "cliente", cliente.get("id") or "0000"
    )
    cliente["pasta_nome"] = pasta_nome
    caminho = os.path.join(PASTA_CLIENTES, pasta_nome)
    os.makedirs(caminho, exist_ok=True)
    return caminho


def _aplicar_expiracao_7_dias_locked(estado: dict, agora: datetime) -> bool:
    alterado = False
    ids_remover = []
    for cid, c in estado.get("clientes", {}).items():
        exp_iso = c.get("expira_em_iso")
        if exp_iso:
            try:
                exp_dt = datetime.fromisoformat(exp_iso)
                if agora >= exp_dt:
                    ids_remover.append(cid)
            except Exception:
                pass
    for cid in ids_remover:
        c = estado["clientes"].pop(cid, None)
        if c and c.get("pasta_nome"):
            pasta_dir = os.path.join(PASTA_CLIENTES, c["pasta_nome"])
            if os.path.isdir(pasta_dir):
                shutil.rmtree(pasta_dir, ignore_errors=True)
        alterado = True
    return alterado


def carregar_e_limpar_estado() -> dict:
    agora = agora_br()
    with ESTADO_LOCK:
        estado = _carregar_estado_locked()
        if _aplicar_expiracao_7_dias_locked(estado, agora):
            _salvar_estado_locked(estado)
        return json.loads(json.dumps(estado))


def criar_novo_link_cliente(modulo_inicial: str = "Levantamento de Dados", origem_universal: bool = False) -> dict:
    agora = agora_br()
    cid = secrets.token_hex(6)
    token = secrets.token_urlsafe(9)
    modulo_limpo = modulo_inicial if modulo_inicial in MODULOS else "Levantamento de Dados"
    with ESTADO_LOCK:
        estado = _carregar_estado_locked()
        _aplicar_expiracao_7_dias_locked(estado, agora)
        registro = {
            "id": cid,
            "token": token,
            "origem_universal": bool(origem_universal),
            "nome_razao": "",
            "telefone_cliente": "",
            "modulo": modulo_limpo,
            "modulo_pre_selecionado": modulo_limpo,
            "criado_em": agora.strftime("%d/%m/%Y %H:%M"),
            "criado_em_iso": agora.isoformat(),
            "ultima_atualizacao": agora.strftime("%d/%m/%Y %H:%M"),
            "proposta": None,
            "definido_pelo_admin": False,
            "proposta_aceita": False,
            "proposta_aceita_em": None,
            "formulario_dados": None,
            "contrato_gerado": False,
            "contrato_gerado_em": None,
            "contrato_assinado_arquivo": None,
            "contrato_assinado_em": None,
            "comprovante_arquivo": None,
            "comprovante_em": None,
            "relatorio_arquivo": None,
            "relatorio_postado_em": None,
            "relatorio_postado_iso": None,
            "expira_em": None,
            "expira_em_iso": None,
            "pasta_nome": slug_pasta_cliente("cliente_aguardando", cid),
        }
        _garantir_pasta_cliente(registro)
        estado["clientes"][cid] = registro
        _salvar_estado_locked(estado)
        return json.loads(json.dumps(registro))


def obter_cliente_por_token(token: str) -> dict | None:
    estado = carregar_e_limpar_estado()
    agora_str = agora_br().strftime("%d/%m/%Y %H:%M")
    encontrado = None
    for c in estado.get("clientes", {}).values():
        if c.get("token") == token:
            encontrado = c
            break
    if not encontrado:
        return None
    with ESTADO_LOCK:
        estado_real = _carregar_estado_locked()
        if encontrado["id"] in estado_real.get("clientes", {}):
            estado_real["clientes"][encontrado["id"]]["ultima_atualizacao"] = agora_str
            _salvar_estado_locked(estado_real)
            encontrado["ultima_atualizacao"] = agora_str
    return encontrado


def status_relatorio_cliente(cliente: dict, agora: datetime | None = None) -> dict:
    agora = agora or agora_br()
    prop = cliente.get("proposta") or {}
    sem_campo = bool(prop.get("sem_campo")) or eh_servico_sem_campo(prop.get("modulo"))
    dias_prazo = int(prop.get("dias_prazo") or (2 if sem_campo else 20))
    inicio_iso = cliente.get("proposta_aceita_em_iso") or cliente.get("criado_em_iso")
    try:
        dt_inicio = datetime.fromisoformat(inicio_iso) if inicio_iso else agora
    except Exception:
        dt_inicio = agora

    if sem_campo:
        dt_liberacao = dt_inicio + timedelta(hours=48)
        prazo_label = "48 horas"
    else:
        dt_liberacao = dt_inicio + timedelta(days=dias_prazo)
        prazo_label = f"{dias_prazo} dias corridos"

    prazo_cumprido = agora >= dt_liberacao
    horas_restantes = max(0, math.ceil(max(0.0, (dt_liberacao - agora).total_seconds()) / 3600.0))
    dias_restantes_prazo = max(0, (dt_liberacao - agora).days)

    relatorio_disponivel = bool(cliente.get("relatorio_arquivo")) and prazo_cumprido
    expira_txt = cliente.get("expira_em") or ""
    dias_restantes_7d = None
    if cliente.get("expira_em_iso"):
        try:
            dt_exp = datetime.fromisoformat(cliente["expira_em_iso"])
            dias_restantes_7d = max(0, math.ceil((dt_exp - agora).total_seconds() / 86400.0))
        except Exception:
            dias_restantes_7d = None

    return {
        "sem_campo": sem_campo,
        "prazo_label": prazo_label,
        "dias_prazo": dias_prazo,
        "horas_restantes": horas_restantes,
        "data_liberacao_prevista": dt_liberacao.strftime("%d/%m/%Y %H:%M"),
        "prazo_cumprido": prazo_cumprido,
        "dias_restantes_prazo": dias_restantes_prazo,
        "tem_arquivo_relatorio": bool(cliente.get("relatorio_arquivo")),
        "relatorio_disponivel": relatorio_disponivel,
        "expira_em": expira_txt,
        "dias_restantes_7d": dias_restantes_7d,
    }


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
    if logo_info:
        reader_logo, lw, lh = logo_info
        pad_v = max(2.0, (altura_banner - lh) / 2.0)
        c.drawImage(reader_logo, x + 8.0, y_base + pad_v, width=lw, height=lh, mask="auto")
        x_conteudo = x + 8.0 + lw + 10.0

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


def gerar_pdf_proposta_bytes(cliente: dict) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4
    m_esq = 45.0
    m_dir = 45.0
    m_sup = 45.0
    m_inf = 48.0
    util_w = largura - m_esq - m_dir

    prop = cliente.get("proposta") or {}
    nome_cli = prop.get("cliente") or cliente.get("nome_razao") or "Não informado"
    modulo = prop.get("modulo") or cliente.get("modulo") or "Não informado"
    local = prop.get("local") or "Não informado"
    prazo = prop.get("prazo_dias") or "Não informado"
    calculado_em = prop.get("calculado_em") or agora_br().strftime("%d/%m/%Y %H:%M")
    investimento = prop.get("investimento") or "A combinar"
    pagamento = prop.get("pagamento") or "50% na contratação + 50% na entrega"
    incluso = prop.get("incluso") or []

    def nova_pag():
        c.showPage()
        c.setFont("Helvetica", 9.0)
        return altura - m_sup

    logo_proposta = carregar_logo_pdf(max_largura=48.0, max_altura=34.0)
    y = altura - m_sup

    y = desenhar_banner_cabecalho(
        c=c,
        x=m_esq,
        y_topo=y,
        largura_banner=util_w,
        altura_banner=42.0,
        titulo="A.I.C - AGÊNCIA DE INVESTIGAÇÃO CHARLIE",
        subtitulo="Investigação Particular  |  (19) 99025-6320  |  charlie.investigacaosp@gmail.com",
        cor_fundo=COR_PRIMARIA,
        cor_borda=COR_PRIMARIA,
        logo_info=logo_proposta,
    )
    y -= 18.0

    c.setFillColor(COR_PRIMARIA)
    c.setFont("Helvetica-Bold", 12.0)
    c.drawCentredString(largura / 2.0, y, "PROPOSTA COMERCIAL DE SERVIÇOS")
    y -= 13.0
    c.setFillColor(COR_TEXTO_SUAVE)
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(
        largura / 2.0,
        y,
        "Atuação em conformidade com a Lei Federal nº 13.432/2017 e Lei Geral de Proteção de Dados (Lei nº 13.709/2018)",
    )
    y -= 18.0

    def desenhar_titulo_secao(y_pos: float, titulo_sec: str) -> float:
        c.setFillColor(COR_PRIMARIA)
        c.setFont("Helvetica-Bold", 9.8)
        c.drawString(m_esq, y_pos - 6, titulo_sec)
        c.setStrokeColor(COR_BORDA)
        c.setLineWidth(0.8)
        c.line(m_esq, y_pos - 11, largura - m_dir, y_pos - 11)
        c.setFillColor(colors.black)
        return y_pos - 20.0

    y = desenhar_titulo_secao(y, "1. DADOS CADASTRAIS INICIAIS E ESCOPO")
    linhas_dados = [
        ("NOME / RAZÃO SOCIAL:", nome_cli),
        ("MODALIDADE:", modulo),
        ("LOCAL / EXECUÇÃO:", local),
        ("PRAZO:", prazo),
        ("ORÇAMENTO GERADO EM:", calculado_em),
    ]
    w_esq = 150.0
    w_dir = util_w - w_esq
    for rot, val in linhas_dados:
        linhas_v = quebrar_linhas(c, str(val), w_dir - 12, "Helvetica", 9.0)
        alt_r = max(18.0, len(linhas_v) * 11.5 + 6.0)
        if y - alt_r < m_inf:
            y = nova_pag()
        y_base = y - alt_r
        c.setFillColor(COR_FUNDO_CAB)
        c.setStrokeColor(COR_BORDA)
        c.setLineWidth(0.6)
        c.rect(m_esq, y_base, w_esq, alt_r, stroke=1, fill=1)
        c.setFillColor(colors.white)
        c.rect(m_esq + w_esq, y_base, w_dir, alt_r, stroke=1, fill=1)
        c.setFillColor(COR_PRIMARIA)
        c.setFont("Helvetica-Bold", 8.4)
        c.drawString(m_esq + 6, y - 12.0, rot)
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 9.0)
        yy = y - 12.0
        for lv in linhas_v:
            c.drawString(m_esq + w_esq + 6, yy, lv)
            yy -= 11.5
        y = y_base

    y -= 14.0
    if y < m_inf + 60:
        y = nova_pag()
    y = desenhar_titulo_secao(y, "2. O QUE ESTÁ INCLUSO")
    for item in incluso:
        linhas_it = quebrar_linhas(c, f"• {item}", util_w - 8, "Helvetica", 9.2)
        for li in linhas_it:
            if y < m_inf:
                y = nova_pag()
            c.setFillColor(colors.black)
            c.setFont("Helvetica", 9.2)
            c.drawString(m_esq + 4, y, li)
            y -= 13.0
        y -= 2.0

    y -= 10.0
    if y < m_inf + 65:
        y = nova_pag()
    y = desenhar_titulo_secao(y, "3. INVESTIMENTO E CONDIÇÕES DE PAGAMENTO")
    linhas_val = [
        ("VALOR TOTAL:", investimento),
        ("CONDIÇÕES DE PAGAMENTO:", pagamento),
    ]
    for rot, val in linhas_val:
        linhas_v = quebrar_linhas(c, str(val), w_dir - 12, "Helvetica-Bold" if rot == "VALOR TOTAL:" else "Helvetica", 9.5)
        alt_r = max(20.0, len(linhas_v) * 12.5 + 6.0)
        if y - alt_r < m_inf:
            y = nova_pag()
        y_base = y - alt_r
        c.setFillColor(COR_FUNDO_CAB)
        c.setStrokeColor(COR_BORDA)
        c.rect(m_esq, y_base, w_esq, alt_r, stroke=1, fill=1)
        c.setFillColor(colors.white)
        c.rect(m_esq + w_esq, y_base, w_dir, alt_r, stroke=1, fill=1)
        c.setFillColor(COR_PRIMARIA)
        c.setFont("Helvetica-Bold", 8.4)
        c.drawString(m_esq + 6, y - 12.5, rot)
        c.setFillColor(COR_DESTAQUE if rot == "VALOR TOTAL:" else colors.black)
        c.setFont("Helvetica-Bold" if rot == "VALOR TOTAL:" else "Helvetica", 9.5)
        yy = y - 12.5
        for lv in linhas_v:
            c.drawString(m_esq + w_esq + 6, yy, lv)
            yy -= 12.0
        y = y_base

    y -= 14.0
    if y < m_inf + 90:
        y = nova_pag()
    y = desenhar_titulo_secao(y, "4. POR QUE CONTRATAR A A.I.C — AGÊNCIA DE INVESTIGAÇÃO CHARLIE")
    intro_p = (
        "Quando a decisão exige clareza e segurança, improviso custa caro. A A.I.C — Agência de "
        "Investigação Charlie atua com cumprimento rigoroso das leis, atuação firme na discrição "
        "e foco em evidências objetivas para proteger seus interesses do início ao fim."
    )
    y = desenhar_paragrafos_recuados(c, intro_p, m_esq, y, util_w, 13.0, "Helvetica", 9.0, 0.0, m_inf, nova_pag)
    y -= 4.0

    pilares = [
        "Cumprimento rigoroso das leis: apuração conduzida dentro da legalidade, com métodos lícitos e ética profissional.",
        "Atuação firme na discrição: postura reservada e criteriosa em campo para evitar exposição ou alertas indevidos.",
        "Provas organizadas e claras: registros técnicos e relatório circunstanciado prontos para orientar suas próximas decisões.",
    ]
    for pil in pilares:
        y = desenhar_paragrafos_recuados(c, f"• {pil}", m_esq + 4, y, util_w - 4, 13.0, "Helvetica", 9.0, 0.0, m_inf, nova_pag)

    y -= 14.0
    if y < m_inf + 65:
        y = nova_pag()
    c.setStrokeColor(COR_BORDA)
    c.setLineWidth(0.7)
    c.line(m_esq, y, largura - m_dir, y)
    y -= 14.0

    c.setFillColor(COR_PRIMARIA)
    c.setFont("Helvetica-Bold", 9.8)
    c.drawString(m_esq, y, "Robert Moises Eduardo da Silva")
    y -= 12.0
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 9.0)
    c.drawString(m_esq, y, "A.I.C — Agência de Investigação Charlie  |  I.M.: 687906")
    y -= 12.0
    c.drawString(m_esq, y, "E-mail: charlie.investigacaosp@gmail.com  |  Telefone/WhatsApp: (19) 99025-6320  |  Base: Piracicaba - SP")

    c.save()
    buffer.seek(0)
    return buffer.getvalue()


def montar_qualificacao_e_clausulas(dados: dict) -> tuple[str, list[tuple[str, str]]]:
    contratante = dados.get("razao_social") or "CONTRATANTE"
    cnpj_cpf = dados.get("cnpj_cpf") or "não informado"
    ie_parte = f", Inscrição Estadual nº {dados['inscricao_estadual']}" if dados.get("inscricao_estadual") else ""
    endereco_parte = dados.get("logradouro") or "não informado"
    bairro_parte = dados.get("bairro") or "não informado"
    cidade_uf_parte = dados.get("cidade_uf") or "Piracicaba/SP"
    cep_parte = dados.get("cep") or "não informado"
    tel_parte = dados.get("telefone") or "não informado"
    email_parte = dados.get("email") or "não informado"

    if dados.get("rep_nome"):
        rep_texto = (
            f", neste ato representada na forma de seu ato constitutivo por seu(sua) representante legal "
            f"{dados['rep_nome']}, nacionalidade {dados.get('rep_nacionalidade') or 'brasileiro(a)'}, "
            f"estado civil {dados.get('rep_estado_civil') or 'não informado'}, profissão {dados.get('rep_profissao') or 'não informada'}, "
            f"cargo/função {dados.get('rep_cargo') or 'Representante Legal'}, portador(a) do RG nº {dados.get('rep_rg') or 'não informado'} "
            f"e inscrito(a) no CPF sob o nº {dados.get('rep_cpf') or 'não informado'}."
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

    modulo_atual = dados.get("modulo") or "Trabalhista"
    modulo_upper = modulo_atual.upper()
    sem_campo = eh_servico_sem_campo(modulo_atual)
    desc_modulo = DESCRICAO_MODULO_CONTRATO.get(
        modulo_atual,
        "diligências técnicas de investigação privada e coleta lícita de dados e informações",
    )

    inv_nome = (dados.get("investigado_nome") or "").strip()
    inv_tel = (dados.get("investigado_telefone") or "").strip()
    inv_cpf = (dados.get("investigado_cpf") or "").strip()
    partes_alvo = []
    if inv_nome:
        partes_alvo.append(f"Nome: {inv_nome}")
    if inv_tel:
        partes_alvo.append(f"Telefone: {inv_tel}")
    if inv_cpf:
        partes_alvo.append(f"CPF: {inv_cpf}")
    if dados.get("alvo_bem") and not inv_nome:
        partes_alvo.append(dados["alvo_bem"])
    alvo = " | ".join(partes_alvo) if partes_alvo else "não informado"

    prazo = dados.get("prazo_dias") or "20 dias corridos"
    foro = dados.get("foro") or "Piracicaba/SP"

    if sem_campo:
        texto_clausula_2 = (
            "Os serviços consistirão em consulta e consolidação documental/digital em fontes públicas e "
            "bases lícitas, sem trabalho de campo, com prazo de entrega de até 48 horas, contados a "
            "partir da confirmação do pagamento da primeira parcela (sinal) e do fornecimento das "
            "informações indispensáveis pelo CONTRATANTE.\n"
            "Parágrafo Primeiro: Ao término da apuração, o CONTRATADO entregará ao CONTRATANTE um "
            "Relatório Circunstanciado e Factual contendo o registro objetivo das informações obtidas "
            "licitamente, conforme o art. 9º da Lei nº 13.432/2017."
        )
    else:
        texto_clausula_2 = (
            f"As diligências serão executadas em dias e horários estratégicos, de acordo com a "
            f"necessidade técnica da apuração e a rotina do(a) investigado(a), dentro do prazo "
            f"estipulado e acordado entre as partes de {prazo}, contado a partir da confirmação do "
            f"pagamento da primeira parcela (sinal) e do fornecimento das informações indispensáveis "
            f"pelo CONTRATANTE, sem obrigatoriedade de quantidade fixa de dias de atuação nem de "
            f"horas ou turnos pré-determinados neste contrato.\n"
            f"Parágrafo Primeiro: Ao término da apuração, o CONTRATADO entregará ao CONTRATANTE um "
            f"Relatório Circunstanciado e Factual contendo o registro objetivo das informações obtidas "
            f"licitamente, conforme o art. 9º da Lei nº 13.432/2017."
        )

    valor_num = parse_valor_moeda(str(dados.get("valor_total") or ""))
    if valor_num is not None:
        total_fmt = formatar_numero_br(valor_num)
        metade_fmt = formatar_numero_br(valor_num / 2.0)
        bloco_valores = (
            f"Pelos serviços descritos na Cláusula 1ª, o CONTRATANTE pagará ao CONTRATADO o valor "
            f"total líquido de R$ {total_fmt}, a ser quitado da seguinte forma:\n"
            f"• Sinal (50%): O valor de R$ {metade_fmt} no ato da assinatura deste instrumento, a título "
            f"de início das operações, reservas logísticas e cobertura de custos mobilizados;\n"
            f"• Saldo Remanescente (50%): O valor de R$ {metade_fmt} na conclusão da apuração ou na "
            f"entrega do Relatório Circunstanciado."
        )
    else:
        total_raw = dados.get("valor_total") or "a combinar"
        bloco_valores = (
            f"Pelos serviços descritos na Cláusula 1ª, o CONTRATANTE pagará ao CONTRATADO o valor "
            f"total líquido de R$ {total_raw}, a ser quitado da seguinte forma:\n"
            f"• Sinal (50%): 50% do valor ajustado no ato da assinatura deste instrumento;\n"
            f"• Saldo Remanescente (50%): 50% restantes na entrega do Relatório Circunstanciado."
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
            "CLÁUSULA 2ª - DA DINÂMICA DAS DILIGÊNCIAS, PRAZO E RELATÓRIO",
            texto_clausula_2,
        ),
        (
            "CLÁUSULA 3ª - DOS HONORÁRIOS, FORMA DE PAGAMENTO E NOTA FISCAL",
            f"{bloco_valores}\n"
            f"Parágrafo Primeiro: Os pagamentos deverão ser efetuados via transferência bancária ou PIX "
            f"para a chave +5519989317739, servindo o comprovante bancário como recibo.\n"
            f"Parágrafo Segundo: Como prestador autônomo regularmente inscrito no cadastro municipal, "
            f"o CONTRATADO emitirá a respectiva Nota Fiscal de Serviços Eletrônica (NFS-e) referente aos "
            f"honorários recebidos."
        ),
        (
            "CLÁUSULA 4ª - DA LEGALIDADE E LIMITES DA ATUAÇÃO",
            "O CONTRATADO atuará estritamente dentro dos limites estabelecidos pela Constituição Federal, "
            "pelo Código Penal e pela Lei nº 13.432/2017, sendo expressamente vedada a realização de "
            "quaisquer atos ilícitos.\n"
            "Parágrafo Único: O CONTRATANTE declara expressamente possuir legítimo interesse jurídico, moral "
            "ou patrimonial na contratação da investigação, responsabilizando-se civil e criminalmente pela "
            "veracidade das informações fornecidas."
        ),
        (
            "CLÁUSULA 5ª - DO SIGILO ABSOLUTO E PROTEÇÃO DE DADOS (LGPD)",
            "As partes obrigam-se a manter o mais absoluto sigilo e confidencialidade sobre a existência "
            "deste contrato, a identidade dos envolvidos e todo o conteúdo apurado, nos termos da Lei nº "
            "13.432/2017 e da Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018 - LGPD)."
        ),
        (
            "CLÁUSULA 6ª - DA RESCISÃO CONTRATUAL E INADIMPLEMENTO",
            "O presente contrato poderá ser rescindido por qualquer das partes mediante comunicação formal "
            "por escrito, observando-se a não restituição do sinal em caso de desistência após o início "
            "das apurações."
        ),
        (
            "CLÁUSULA 7ª - DO FORO",
            f"Para dirimir quaisquer controvérsias oriundas deste contrato, as partes elegem o Foro da "
            f"Comarca de {foro}, com renúncia expressa a qualquer outro."
        ),
    ]

    if dados.get("observacoes"):
        clausulas.append(("DISPOSIÇÕES COMPLEMENTARES", dados["observacoes"]))

    return f"{qual_contratante}\n\n{qual_contratado}", clausulas


def gerar_pdf_contrato_bytes(dados: dict) -> bytes:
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
        f"Instrumento Particular Regido pela Lei Federal nº 13.432/2017 e Código Civil Brasileiro | Módulo: {(dados.get('modulo') or 'Trabalhista').upper()}",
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
    agora = agora_br()
    cidade_local = re.split(r"[/\-]", dados.get("foro") or "Piracicaba")[0].strip()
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
    c.drawString(x_esq, y, f"CONTRATANTE - {(dados.get('razao_social') or 'CONTRATANTE')[:34]}")
    c.drawString(x_dir, y, "CONTRATADO - DETETIVE PARTICULAR")
    y -= 11

    c.setFont("Helvetica", 8.5)
    c.drawString(x_esq, y, f"CNPJ/CPF: {dados.get('cnpj_cpf') or '-'}")
    c.drawString(x_dir, y, "Robert Moisés Eduardo da Silva | CPF: 333.356.558-77")
    y -= 11

    rep_resumo = f"Rep. Legal: {dados.get('rep_nome') or ''}" + (
        f" (CPF: {dados['rep_cpf']})" if dados.get("rep_cpf") else ""
    )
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
    return buffer.getvalue()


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
            texto_direita=f"PROTOCOLO: {protocolo}",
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
    y_cab_b = y - 22.0
    c.setFillColor(COR_FUNDO_CAB)
    c.setStrokeColor(COR_BORDA)
    c.setLineWidth(0.6)
    c.rect(m_esq, y_cab_b, w_c1, 22.0, stroke=1, fill=1)
    c.rect(m_esq + w_c1, y_cab_b, w_c2, 22.0, stroke=1, fill=1)
    c.rect(m_esq + w_c1 + w_c2, y_cab_b, w_c3, 22.0, stroke=1, fill=1)

    c.setFillColor(COR_PRIMARIA)
    c.setFont("Helvetica-Bold", 8.0)
    c.drawCentredString(m_esq + w_c1 / 2.0, y - 14, "TOTAL DE FOTOS ANEXADAS")
    c.drawCentredString(m_esq + w_c1 + w_c2 / 2.0, y - 14, "FOLHAS DE EVIDÊNCIAS")
    c.drawCentredString(m_esq + w_c1 + w_c2 + w_c3 / 2.0, y - 14, "DISTRIBUIÇÃO NAS PÁGINAS")

    y_val_b = y_cab_b - 22.0
    c.setFillColor(colors.white)
    c.rect(m_esq, y_val_b, w_c1, 22.0, stroke=1, fill=1)
    c.rect(m_esq + w_c1, y_val_b, w_c2, 22.0, stroke=1, fill=1)
    c.rect(m_esq + w_c1 + w_c2, y_val_b, w_c3, 22.0, stroke=1, fill=1)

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

            for titulo_reg, legenda, reader, w_px, h_px in fotos_preparadas[idx : idx + 2]:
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


# ==============================================================================
# TEMPLATES HTML — ÁREA ADMINISTRATIVA
# ==============================================================================

HTML_LOGIN_ADMIN = """<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>A.I.C — Login Administrativo</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      padding: 16px; background: #070d19; color: #e2e8f0; font-family: Arial, sans-serif;
    }
    .card {
      width: 100%; max-width: 380px; background: #0e192d; border: 1px solid #1e293b;
      border-radius: 10px; padding: 22px;
    }
    .sigla { font-size: 24px; font-weight: bold; color: #38bdf8; letter-spacing: 2px; }
    .sub { font-size: 12px; color: #94a3b8; margin: 4px 0 16px; }
    label { display: block; font-size: 12px; color: #cbd5e1; margin-bottom: 4px; }
    input {
      width: 100%; padding: 9px 10px; margin-bottom: 12px; border-radius: 6px;
      border: 1px solid #293b56; background: #08101e; color: #f8fafc; font-size: 14px;
    }
    button {
      width: 100%; padding: 11px; border: none; border-radius: 6px;
      background: #0284c7; color: #fff; font-weight: bold; font-size: 14px; cursor: pointer;
    }
    .erro { color: #fca5a5; font-size: 13px; margin-bottom: 10px; }
  </style>
</head>
<body>
  <form class="card" method="post" action="/admin/login">
    <div class="sigla">A.I.C</div>
    <div class="sub">Painel Administrativo // Acesso Restrito</div>
    {% if erro %}<div class="erro">{{ erro }}</div>{% endif %}
    <label>Usuário</label>
    <input type="text" name="usuario" required />
    <label>Senha</label>
    <input type="password" name="senha" required />
    <button type="submit">ENTRAR</button>
  </form>
</body>
</html>
"""

HTML_ADMIN_BASE = """<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>A.I.C — Painel Unificado</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; font-family: Arial, sans-serif; background: #070d19; color: #e2e8f0; position: relative; }
    .marca-dagua-aic {
      position: fixed;
      inset: 0;
      z-index: 1;
      pointer-events: none;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }
    .marca-dagua-aic img {
      width: min(440px, 70vw);
      max-height: 70vh;
      object-fit: contain;
      opacity: 0.12;
      filter: grayscale(15%) contrast(1.08);
      user-select: none;
    }
    .layout { display: flex; min-height: 100vh; position: relative; z-index: 2; }
    .sidebar {
      width: 250px; background: rgba(11, 19, 36, 0.88); border-right: 1px solid #1e293b;
      padding: 18px 14px; flex-shrink: 0;
    }
    .brand { text-align: center; border-bottom: 1px solid #1e293b; padding-bottom: 14px; margin-bottom: 16px; }
    .brand-sigla { font-size: 26px; font-weight: bold; color: #38bdf8; letter-spacing: 2px; }
    .brand-sub { font-size: 11px; color: #94a3b8; margin-top: 4px; }
    .menu-label { font-size: 11px; text-transform: uppercase; color: #64748b; margin: 14px 0 8px 4px; font-weight: bold; }
    .nav-btn {
      display: block; width: 100%; text-align: left; padding: 10px 12px; margin-bottom: 8px;
      border-radius: 6px; text-decoration: none; color: #cbd5e1; background: rgba(17, 28, 51, 0.85);
      border: 1px solid #1e293b; font-size: 13px; font-weight: bold;
    }
    .nav-btn.ativo { background: #0284c7; color: #fff; border-color: #38bdf8; }
    .main { flex: 1; padding: 20px; max-width: 1040px; }
    .topbar {
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap;
      gap: 10px; background: rgba(14, 25, 45, 0.84); border: 1px solid #1e293b; border-radius: 8px;
      padding: 12px 16px; margin-bottom: 18px;
    }
    .topbar-title { font-size: 15px; font-weight: bold; color: #38bdf8; }
    .card {
      background: rgba(14, 25, 45, 0.78); border: 1px solid #1e293b; border-radius: 8px;
      padding: 16px; margin-bottom: 16px;
    }
    .card h3 {
      margin: 0 0 12px 0; font-size: 14px; color: #7dd3fc; text-transform: uppercase;
      border-bottom: 1px solid #1e293b; padding-bottom: 8px;
    }
    .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
    .grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
    .grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
    label { display: block; font-size: 12px; color: #cbd5e1; margin-bottom: 4px; }
    input, textarea, select {
      width: 100%; padding: 9px 10px; border-radius: 6px; border: 1px solid #293b56;
      background: rgba(8, 16, 30, 0.9); color: #f8fafc; font-size: 14px;
    }
    textarea { min-height: 100px; resize: vertical; }
    .btn-prim {
      padding: 10px 15px; border: none; border-radius: 6px; background: #0284c7;
      color: #fff; font-size: 13px; font-weight: bold; cursor: pointer; text-decoration: none; display: inline-block;
    }
    .btn-prim:hover { background: #0369a1; }
    .btn-sec {
      padding: 9px 13px; border-radius: 6px; background: #1e293b; color: #e2e8f0;
      border: 1px solid #334155; font-size: 13px; font-weight: bold; cursor: pointer; text-decoration: none; display: inline-block;
    }
    .btn-ok {
      padding: 9px 13px; border-radius: 6px; background: #0c2742; color: #7dd3fc;
      border: 1px solid #38bdf8; font-size: 13px; font-weight: bold; cursor: pointer; text-decoration: none; display: inline-block;
    }
    .btn-del {
      padding: 8px 12px; border-radius: 6px; background: #2a1418; color: #fca5a5;
      border: 1px solid #7f1d1d; font-size: 12px; font-weight: bold; cursor: pointer;
    }
    .btn-wpp-envio {
      padding: 9px 14px; border-radius: 6px; background: #128c7e; color: #ffffff;
      border: 1px solid #25d366; font-size: 13px; font-weight: bold; cursor: pointer; text-decoration: none; display: inline-block;
    }
    .btn-submit {
      width: 100%; padding: 13px; border: none; border-radius: 8px;
      background: #0284c7; color: #fff; font-size: 15px; font-weight: bold; cursor: pointer;
    }
    .aviso {
      padding: 11px 14px; border-radius: 6px; background: rgba(8, 47, 73, 0.88); border: 1px solid #38bdf8;
      color: #e0f2fe; font-size: 13px; margin-bottom: 14px;
    }
    .cliente-box {
      background: rgba(9, 18, 34, 0.82); border: 1px solid #1e293b; border-radius: 8px;
      padding: 14px; margin-bottom: 12px;
    }
    .cliente-topo {
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;
      margin-bottom: 6px;
    }
    .cliente-nome { font-size: 15px; font-weight: bold; color: #f8fafc; }
    .cliente-nome-link { font-size: 16px; font-weight: bold; color: #38bdf8; text-decoration: none; }
    .cliente-nome-link:hover { text-decoration: underline; color: #7dd3fc; }
    .meta { font-size: 12px; color: #94a3b8; margin-bottom: 10px; }
    .acoes { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .link-box {
      margin-top: 14px; padding: 14px; border-radius: 8px;
      background: rgba(8, 16, 30, 0.88); border: 1px solid #38bdf8;
    }
    .link-convite-header {
      display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
    }
    .link-convite-logo {
      width: 56px; height: 56px; object-fit: cover; border-radius: 8px;
      border: 1px solid #38bdf8; background: #0f172a; flex-shrink: 0;
    }
    .link-convite-texto {
      font-size: 14px; font-weight: bold; color: #f8fafc; line-height: 1.4;
    }
    .link-row { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
    .link-row input { flex: 1; min-width: 240px; }
    .resumo-linha {
      display: flex; justify-content: space-between; align-items: center;
      padding: 8px 10px; border-bottom: 1px solid #1e293b; font-size: 13px;
    }
    .resumo-linha:last-child { border-bottom: none; }
    .destaque-total {
      font-size: 18px; font-weight: bold; color: #38bdf8;
    }
    .detalhe-item {
      background: rgba(9, 18, 34, 0.85); border: 1px solid #1e293b; border-left: 3px solid #38bdf8;
      border-radius: 6px; padding: 12px 14px; margin-bottom: 10px;
    }
    .detalhe-lbl { font-size: 11px; text-transform: uppercase; color: #7dd3fc; font-weight: bold; margin-bottom: 4px; }
    .detalhe-val { font-size: 15px; color: #f8fafc; font-weight: bold; }
    .badge-alta {
      color: #34d399; border: 1px solid rgba(52, 211, 153, 0.55); background: rgba(16, 185, 129, 0.12);
      padding: 3px 9px; border-radius: 5px; font-size: 11px; font-weight: bold;
    }
    .badge-media {
      color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.55); background: rgba(245, 158, 11, 0.12);
      padding: 3px 9px; border-radius: 5px; font-size: 11px; font-weight: bold;
    }
    .controle-flutuante {
      position: fixed;
      right: 18px;
      bottom: 18px;
      z-index: 999;
      width: 310px;
      max-width: calc(100vw - 24px);
      background: #0e192d;
      border: 1px solid #38bdf8;
      border-radius: 10px;
      box-shadow: 0 12px 30px rgba(0, 0, 0, 0.55);
      overflow: hidden;
    }
    .controle-flutuante-topo {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 10px 12px;
      background: #082f49;
      border-bottom: 1px solid #1e3a5f;
      font-size: 12px;
      font-weight: bold;
      color: #7dd3fc;
    }
    .controle-flutuante-corpo {
      padding: 12px;
    }
    .btn-mini {
      background: #0e192d;
      color: #e0f2fe;
      border: 1px solid #38bdf8;
      border-radius: 5px;
      padding: 3px 8px;
      font-size: 11px;
      font-weight: bold;
      cursor: pointer;
    }
    @media (max-width: 860px) {
      .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 780px) {
      .layout { flex-direction: column; }
      .sidebar { width: 100%; border-right: none; border-bottom: 1px solid #1e293b; }
      .grid-2, .grid-3, .grid-4 { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="marca-dagua-aic" aria-hidden="true">
    <img src="/logo-aic.jpg" alt="" />
  </div>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-sigla">A.I.C</div>
        <div class="brand-sub">AGÊNCIA DE INVESTIGAÇÃO CHARLIE</div>
      </div>
      <div class="menu-label">Gestão & Fluxo</div>
      <a class="nav-btn {{ 'ativo' if aba == 'clientes' else '' }}" href="/admin/clientes">ÁREA DO CLIENTE (PASTA / LINKS)</a>
      <a class="nav-btn {{ 'ativo' if aba == 'lista_clientes' else '' }}" href="/admin/lista-clientes">LISTA DE CLIENTES</a>
      <a class="nav-btn {{ 'ativo' if aba == 'calculadora' else '' }}" href="/admin/calculadora">CALCULADORA</a>
      <a class="nav-btn {{ 'ativo' if aba == 'contratos' else '' }}" href="/admin/contratos">CONTRATOS PDF</a>
      <a class="nav-btn {{ 'ativo' if aba == 'relatorios' else '' }}" href="/admin/relatorios">RELATÓRIOS PDF</a>
      <a class="nav-btn {{ 'ativo' if aba == 'prospeccao' else '' }}" href="/admin/prospeccao">PROSPECÇÃO</a>
      <a class="nav-btn {{ 'ativo' if aba == 'contatos' else '' }}" href="/admin/contatos">CONTATOS</a>
      <a class="nav-btn {{ 'ativo' if aba == 'contatos_sp' else '' }}" href="/admin/contatos-sp">CONTATOS SP (INVESTIGAÇÃO)</a>
    </aside>
    <main class="main">
      <div class="topbar">
        <div class="topbar-title">A.I.C // SISTEMA UNIFICADO</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <a class="btn-ok" href="/admin/contatos-sp">Contatos SP</a>
          <a class="btn-ok" href="/admin/lista-clientes">Lista de clientes</a>
          <a class="btn-ok" href="/admin/prospeccao">Prospecção</a>
          <a class="btn-ok" href="/admin/calculadora">Calculadora</a>
          <a class="btn-ok" href="/admin/clientes">Acessar área do cliente</a>
          <a class="btn-sec" href="/admin/logout">Sair</a>
        </div>
      </div>
      {{ conteudo | safe }}
    </main>
  </div>
</body>
</html>
"""

ADMIN_CONTATOS_SP_BODY = """
{% if aviso %}
  <div class="aviso">{{ aviso }}</div>
{% endif %}

<div class="card">
  <h3>1. Filtrar Contatos Qualificados — Estado de São Paulo (Investigação Particular)</h3>
  <form method="get" action="/admin/contatos-sp">
    <div class="grid-3">
      <div>
        <label for="filtro_cidade_sp">Cidade ou DDD em SP (ex.: Piracicaba, Campinas, 19, 11)</label>
        <input id="filtro_cidade_sp" type="text" name="cidade" value="{{ filtro_cidade }}" placeholder="Todas as cidades de SP" />
      </div>
      <div>
        <label for="filtro_criterio_sp">Critério para Investigação Particular</label>
        <select id="filtro_criterio_sp" name="criterio">
          <option value="">Todos os critérios qualificados</option>
          {% for chave, info in criterios.items() %}
            <option value="{{ chave }}" {{ 'selected' if filtro_criterio == chave else '' }}>{{ info.label }}</option>
          {% endfor %}
        </select>
      </div>
      <div>
        <label for="filtro_status_sp">Status de Abordagem</label>
        <select id="filtro_status_sp" name="status">
          <option value="">Todos os status</option>
          {% for st in ['Novo', 'Contatado', 'Em Negociação', 'Convertido'] %}
            <option value="{{ st }}" {{ 'selected' if filtro_status == st else '' }}>{{ st }}</option>
          {% endfor %}
        </select>
      </div>
    </div>
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;">
      <button type="submit" class="btn-prim">Filtrar Contatos SP</button>
      <a class="btn-sec" href="/admin/contatos-sp">Limpar filtros</a>
    </div>
  </form>
</div>

<div class="grid-2">
  <div class="card">
    <h3>2. Cadastrar Contato Qualificado em SP</h3>
    <form method="post" action="/admin/contatos-sp">
      <input type="hidden" name="acao" value="adicionar" />
      <label for="sp_nome">Nome do Escritório / Empresa / Contato *</label>
      <input id="sp_nome" type="text" name="nome" placeholder="Ex.: Oliveira & Silva Advocacia" required style="margin-bottom:10px;" />

      <div class="grid-2" style="margin-bottom:10px;">
        <div>
          <label for="sp_criterio">Critério de Investigação *</label>
          <select id="sp_criterio" name="criterio">
            {% for chave, info in criterios.items() %}
              <option value="{{ chave }}">{{ info.label }}</option>
            {% endfor %}
          </select>
        </div>
        <div>
          <label for="sp_cidade">Cidade em SP *</label>
          <input id="sp_cidade" type="text" name="cidade" value="Piracicaba" required />
        </div>
      </div>

      <div class="grid-2" style="margin-bottom:10px;">
        <div>
          <label for="sp_telefone">Telefone / WhatsApp (DDD SP) *</label>
          <input id="sp_telefone" type="text" name="telefone" placeholder="(19) 99999-9999" required />
        </div>
        <div>
          <label for="sp_email">E-mail (opcional)</label>
          <input id="sp_email" type="email" name="email" placeholder="contato@escritorio.com.br" />
        </div>
      </div>

      <label for="sp_obs">Observação do Critério / Demanda</label>
      <input id="sp_obs" type="text" name="observacao" placeholder="Ex.: Atua em ações trabalhistas e de família" style="margin-bottom:12px;" />

      <button type="submit" class="btn-prim" style="width:100%;">Salvar na Base SP</button>
    </form>
  </div>

  <div class="card">
    <h3>3. Buscar em Todas as Fontes e Adicionar à Base SP</h3>
    <p style="font-size:12.5px;color:#cbd5e1;margin:0 0 12px;">
      Consulta em paralelo todas as fontes integradas (Gemini + Google Search, Serper/CSE, OpenStreetMap, Base CNPJ e Web) para uma cidade de <strong>São Paulo</strong> dentro do critério selecionado e grava contatos válidos (DDD 11–19).
    </p>
    <form method="post" action="/admin/contatos-sp">
      <input type="hidden" name="acao" value="importar_web" />
      <label for="imp_cidade_sp">Cidade do Estado de São Paulo *</label>
      <input id="imp_cidade_sp" type="text" name="cidade_import" value="{{ filtro_cidade or 'Piracicaba' }}" required style="margin-bottom:10px;" />

      <label for="imp_criterio_sp">Critério de Investigação Particular *</label>
      <select id="imp_criterio_sp" name="criterio_import" style="margin-bottom:12px;">
        {% for chave, info in criterios.items() %}
          <option value="{{ chave }}" {{ 'selected' if filtro_criterio == chave else '' }}>{{ info.label }}</option>
        {% endfor %}
      </select>

      <button type="submit" class="btn-ok" style="width:100%;">Buscar em Todas as Fontes e Importar para SP</button>
    </form>
  </div>
</div>

<div class="card">
  <h3>4. Contatos Encontrados em São Paulo — Critérios de Investigação ({{ contatos | length }})</h3>
  {% if contatos %}
    {% for item in contatos %}
      <div class="cliente-box">
        <div class="cliente-topo">
          <div class="cliente-nome">{{ item.nome }}</div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <span class="{{ 'badge-alta' if item.prioridade == 'ALTA' else 'badge-media' }}">
              Aderência: {{ item.prioridade }}
            </span>
            <span class="btn-sec" style="padding:4px 10px;font-size:11px;">
              {{ item.cidade }} - SP | Status: {{ item.status }}
            </span>
          </div>
        </div>
        <div class="meta">
          <strong>Critério:</strong> {{ item.criterio_label }}<br>
          <strong>Telefone/WhatsApp:</strong> {{ item.telefone }}
          {% if item.email %} | <strong>E-mail:</strong> {{ item.email }}{% endif %}
          {% if item.observacao %} | <strong>Obs.:</strong> {{ item.observacao }}{% endif %}
        </div>
        <div class="acoes">
          <a class="btn-wpp-envio" href="{{ item.wpp_url }}" target="_blank" rel="noopener noreferrer">
            Chamar no WhatsApp
          </a>
          <form method="post" action="/admin/contatos-sp" style="display:flex;gap:6px;align-items:center;margin:0;">
            <input type="hidden" name="acao" value="atualizar_status" />
            <input type="hidden" name="contato_id" value="{{ item.id }}" />
            <select name="novo_status" style="width:auto;padding:7px 9px;font-size:12px;">
              {% for st in ['Novo', 'Contatado', 'Em Negociação', 'Convertido'] %}
                <option value="{{ st }}" {{ 'selected' if item.status == st else '' }}>{{ st }}</option>
              {% endfor %}
            </select>
            <button type="submit" class="btn-sec" style="padding:7px 11px;font-size:12px;">Salvar status</button>
          </form>
          <form method="post" action="/admin/contatos-sp" style="margin:0;">
            <input type="hidden" name="acao" value="excluir" />
            <input type="hidden" name="contato_id" value="{{ item.id }}" />
            <button type="submit" class="btn-del">Excluir</button>
          </form>
        </div>
      </div>
    {% endfor %}
  {% else %}
    <p style="margin:0;font-size:13px;color:#94a3b8;">
      Nenhum contato em São Paulo corresponde aos filtros atuais. Cadastre manualmente ou use a importação por cidade acima.
    </p>
  {% endif %}
</div>
"""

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


ADMIN_CONTATOS_BODY = """
{% if aviso %}
  <div class="aviso">{{ aviso }}</div>
{% endif %}

<div class="card">
  <h3>Novo Contato</h3>
  <form method="post" action="/admin/contatos/novo">
    <div class="grid-3">
      <div>
        <label for="nc_nome">Nome / Empresa / Escritório *</label>
        <input id="nc_nome" type="text" name="nome" required placeholder="Ex.: Silva & Associados Advocacia" />
      </div>
      <div>
        <label for="nc_seg">Segmento</label>
        <input id="nc_seg" type="text" name="segmento" list="lista_segmentos_dir" value="1. Escritórios de Advocacia" placeholder="Ex.: 1. Escritórios de Advocacia" />
        <datalist id="lista_segmentos_dir">
          {% for seg in segmentos %}
            <option value="{{ seg }}"></option>
          {% endfor %}
        </datalist>
      </div>
      <div>
        <label for="nc_cid">Cidade</label>
        <input id="nc_cid" type="text" name="cidade" value="Piracicaba - SP" placeholder="Ex.: Piracicaba - SP" />
      </div>
    </div>

    <div class="grid-3" style="margin-top:12px;">
      <div>
        <label for="nc_end">Endereço</label>
        <input id="nc_end" type="text" name="endereco" placeholder="Rua, número, bairro..." />
      </div>
      <div>
        <label for="nc_tel">Telefone</label>
        <input id="nc_tel" type="text" name="telefone" placeholder="Ex.: (19) 3433-0000" />
      </div>
      <div>
        <label for="nc_wpp">WhatsApp (com DDD)</label>
        <input id="nc_wpp" type="text" name="whatsapp" placeholder="Ex.: (19) 99999-9999" />
      </div>
    </div>

    <div style="margin-top:12px;">
      <label for="nc_canal">Canal / Site / Observação</label>
      <input id="nc_canal" type="text" name="canal" placeholder="Ex.: site.com.br ou Google Maps" />
    </div>

    <div style="margin-top:12px;">
      <button type="submit" class="btn-ok">Salvar Novo Contato</button>
    </div>
  </form>
</div>

<div class="card">
  <h3>Contatos — Diretório Consolidado ({{ total_geral }} registros)</h3>
  <form method="get" action="/admin/contatos">
    <div class="grid-2">
      <div>
        <label for="f_seg">Filtrar por Segmento</label>
        <select id="f_seg" name="segmento">
          <option value="">Todos os segmentos</option>
          {% for seg in segmentos %}
            <option value="{{ seg }}" {{ 'selected' if filtro_segmento == seg else '' }}>{{ seg }}</option>
          {% endfor %}
        </select>
      </div>
      <div>
        <label for="f_busca">Buscar por nome, cidade, endereço ou telefone</label>
        <input id="f_busca" type="text" name="busca" value="{{ filtro_busca }}" placeholder="Digite para filtrar..." />
      </div>
    </div>
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;">
      <button type="submit" class="btn-prim">Filtrar</button>
      <a class="btn-sec" href="/admin/contatos">Limpar</a>
    </div>
  </form>
</div>

<div class="card">
  <h3>Registros ({{ contatos | length }})</h3>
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
        {% if item.wpp_url %}
          <div class="acoes">
            <a class="btn-wpp-envio" href="{{ item.wpp_url }}" target="_blank" rel="noopener noreferrer">
              WhatsApp ({{ item.whatsapp_fmt }})
            </a>
          </div>
        {% endif %}
      </div>
    {% endfor %}
  {% else %}
    <p style="margin:0;font-size:13px;color:#94a3b8;">Nenhum contato encontrado.</p>
  {% endif %}
</div>
"""


@app.route("/admin/contatos/novo", methods=["POST"])
@exigir_admin
def admin_contatos_novo():
    nome = (request.form.get("nome") or "").strip()
    segmento = (request.form.get("segmento") or "Outros").strip()
    cidade = (request.form.get("cidade") or "Piracicaba - SP").strip()
    endereco = (request.form.get("endereco") or "Não informado").strip()
    telefone = (request.form.get("telefone") or "").strip()
    whatsapp_raw = (request.form.get("whatsapp") or "").strip()
    canal = (request.form.get("canal") or "Cadastro Manual").strip()

    if not nome:
        return redirect(url_for("admin_contatos", aviso="Informe o nome do contato."))

    norm = _normalizar_whatsapp_br(whatsapp_raw)
    if not norm and telefone:
        norm = _normalizar_whatsapp_br(telefone)

    telefone_exibicao = telefone or (norm[1] if norm else "Não informado")
    wpp_status = f"Sim — {norm[1]}" if norm else (whatsapp_raw or "Não informado")

    base = carregar_diretorio_contatos()
    novo_id = f"dir_{len(base) + 1:03d}_{secrets.token_hex(2)}"
    base.insert(0, {
        "id": novo_id,
        "segmento": segmento or "Outros",
        "nome": nome,
        "cidade": cidade or "Piracicaba - SP",
        "endereco": endereco or "Não informado",
        "telefone": telefone_exibicao,
        "whatsapp_status": wpp_status,
        "whatsapp_full": norm[0] if norm else "",
        "whatsapp_fmt": norm[1] if norm else "",
        "tem_whatsapp": bool(norm),
        "canal": canal or "Cadastro Manual",
    })
    salvar_diretorio_contatos(base)
    return redirect(url_for("admin_contatos", aviso="Contato salvo com sucesso."))


@app.route("/admin/contatos")
@exigir_admin
def admin_contatos():
    aviso = request.args.get("aviso") or ""
    filtro_segmento = (request.args.get("segmento") or "").strip()
    filtro_busca = (request.args.get("busca") or "").strip()

    base = carregar_diretorio_contatos()
    segmentos = list(dict.fromkeys(i.get("segmento") or "" for i in base if i.get("segmento")))
    busca_norm = normalizar_texto(filtro_busca)

    msg_padrao = (
        f"Olá! Tudo bem? Sou da A.I.C - Agência de Investigação Charlie ({WHATSAPP_AIC_URL}). "
        "Atuamos com investigação particular e inteligência empresarial em Piracicaba e região."
    )

    filtrados: list[dict] = []
    for item in base:
        if filtro_segmento and item.get("segmento") != filtro_segmento:
            continue
        if busca_norm:
            alvo = normalizar_texto(
                f"{item.get('nome', '')} {item.get('cidade', '')} {item.get('endereco', '')} "
                f"{item.get('telefone', '')} {item.get('canal', '')}"
            )
            if busca_norm not in alvo:
                continue

        view_item = dict(item)
        tem_wpp = bool(item.get("tem_whatsapp") and item.get("whatsapp_full"))
        view_item["wpp_url"] = (
            _montar_url_whatsapp_saida(item["whatsapp_full"], msg_padrao)
            if tem_wpp
            else ""
        )
        filtrados.append(view_item)

    corpo = render_template_string(
        ADMIN_CONTATOS_BODY,
        aviso=aviso,
        total_geral=len(base),
        segmentos=segmentos,
        contatos=filtrados,
        filtro_segmento=filtro_segmento,
        filtro_busca=filtro_busca,
    )
    return _render_admin_page("contatos", corpo)


ADMIN_LISTA_CLIENTES_BODY = """
<div class="card">
  <div class="cliente-topo" style="margin-bottom:14px;">
    <h3 style="margin:0;border:none;padding:0;">Lista de clientes</h3>
    <a class="btn-sec" href="/admin/clientes">Voltar à página inicial</a>
  </div>
  <p style="margin:0 0 14px;font-size:13px;color:#cbd5e1;">
    Clique no <strong>nome do cliente</strong> para abrir os dados completos (nome, telefone com link direto para WhatsApp, cidade e valor da proposta).
  </p>
  {% if clientes %}
    {% for item in clientes %}
      <div class="cliente-box">
        <div class="cliente-topo">
          <a class="cliente-nome-link" href="/admin/lista-clientes/{{ item.id }}">{{ item.nome }}</a>
          <span class="btn-sec" style="padding:4px 10px;font-size:11px;">
            {{ item.cidade }} — {{ item.valor_proposta }}
          </span>
        </div>
        <div class="meta">
          Telefone: {{ item.telefone or 'Não informado' }} | Módulo: {{ item.modulo }}
        </div>
      </div>
    {% endfor %}
  {% else %}
    <p style="margin:0;font-size:13px;color:#94a3b8;">Nenhum cliente encontrado.</p>
  {% endif %}
</div>
"""

ADMIN_DETALHE_CLIENTE_BODY = """
<div class="card">
  <div class="cliente-topo" style="margin-bottom:14px;">
    <h3 style="margin:0;border:none;padding:0;">Dados do cliente</h3>
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <a class="btn-sec" href="/admin/lista-clientes">Lista de clientes</a>
      <a class="btn-prim" href="/admin/clientes">Voltar à página inicial</a>
    </div>
  </div>

  <div class="detalhe-item">
    <div class="detalhe-lbl">Nome</div>
    <div class="detalhe-val">{{ detalhe.nome }}</div>
  </div>

  <div class="detalhe-item">
    <div class="detalhe-lbl">Telefone (WhatsApp)</div>
    <div class="detalhe-val">
      {% if detalhe.wa_url %}
        <a href="{{ detalhe.wa_url }}" target="_blank" rel="noopener noreferrer" class="btn-wpp-envio">
          {{ detalhe.telefone }} — Abrir WhatsApp (wa.me)
        </a>
      {% else %}
        <span>{{ detalhe.telefone or 'Não informado' }}</span>
      {% endif %}
    </div>
  </div>

  <div class="detalhe-item">
    <div class="detalhe-lbl">Cidade</div>
    <div class="detalhe-val">{{ detalhe.cidade }}</div>
  </div>

  <div class="detalhe-item">
    <div class="detalhe-lbl">Valor da proposta</div>
    <div class="detalhe-val" style="color:#38bdf8;font-size:18px;">{{ detalhe.valor_proposta }}</div>
  </div>

  <div style="margin-top:16px;display:flex;gap:10px;flex-wrap:wrap;">
    <a class="btn-prim" href="/admin/clientes">Voltar à página inicial</a>
    <a class="btn-sec" href="/admin/lista-clientes">Voltar para lista de clientes</a>
  </div>
</div>
"""

ADMIN_PROSPECCAO_BODY = """
{% if aviso %}
  <div class="aviso">{{ aviso }}</div>
{% endif %}

<div class="card">
  <h3>1. Buscar Empresas / Escritórios — Qualquer Cidade (Gemini + Google Search + Bases Abertas)</h3>
  <form id="form_prospeccao" method="post" action="/admin/prospeccao">
    <div class="grid-3">
      <div>
        <label for="prosp_ramo">O que deseja pesquisar (ex.: escritório de advocacia, sorveteria, mecânica)</label>
        <input id="prosp_ramo" type="text" name="ramo" value="{{ form_prosp.ramo }}" placeholder="Ex.: escritório de advocacia, sorveteria, mecânica..." required />
      </div>
      <div>
        <label for="prosp_cidade">Cidade (capital ou interior)</label>
        <input id="prosp_cidade" type="text" name="cidade" value="{{ form_prosp.cidade }}" placeholder="Ex.: Piracicaba" required />
      </div>
      <div>
        <label for="prosp_uf">Estado (UF)</label>
        <input id="prosp_uf" type="text" name="uf" value="{{ form_prosp.uf }}" maxlength="2" placeholder="SP" required />
      </div>
    </div>

    <div style="margin-top:12px;">
      <label for="prosp_mensagem">Mensagem para enviar pelo WhatsApp (19990256320)</label>
      <textarea id="prosp_mensagem" name="mensagem" rows="3">{{ form_prosp.mensagem }}</textarea>
    </div>

    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:14px;">
      <button type="submit" name="acao" value="pesquisar" class="btn-prim">Pesquisar</button>
      <button type="button" class="btn-sec" onclick="apagarCamposPesquisa()">Apagar pesquisa</button>
      <button type="submit" name="acao" value="limpar_resultados" class="btn-del">Limpar pesquisa encontrada</button>
    </div>
  </form>
</div>

<div class="card">
  <h3>2. Pesquisa Encontrada — Celulares e Fixos +55 (DDD) ({{ resultados | length }})</h3>
  {% if resultados %}
    {% for item in resultados %}
      <div class="cliente-box">
        <div class="cliente-topo">
          <div class="cliente-nome">{{ item.nome }}</div>
          <span class="btn-sec" style="padding:4px 10px;font-size:11px;">
            {{ item.tipo_linha or 'Contato' }}: {{ item.whatsapp_fmt }} | {{ item.fonte }}
          </span>
        </div>
        <div class="meta">
          Local: {{ item.endereco }} | Envio pelo número A.I.C: <strong>19990256320</strong>
        </div>
        <div class="acoes">
          <a class="btn-wpp-envio" href="{{ item.wpp_url }}" target="_blank" rel="noopener noreferrer">
            Enviar mensagem (19990256320)
          </a>
        </div>
      </div>
    {% endfor %}
  {% else %}
    <p style="margin:0;font-size:13px;color:#94a3b8;">
      Nenhuma empresa ou escritório listado no momento. Preencha os campos acima e clique em <strong>Pesquisar</strong>.
    </p>
  {% endif %}
</div>

<script>
  function apagarCamposPesquisa() {
    const ramo = document.getElementById("prosp_ramo");
    const cidade = document.getElementById("prosp_cidade");
    const uf = document.getElementById("prosp_uf");
    if (ramo) ramo.value = "";
    if (cidade) cidade.value = "";
    if (uf) uf.value = "SP";
    if (ramo) ramo.focus();
  }
</script>
"""

ADMIN_CALCULADORA_BODY = """
{% if aviso %}
  <div class="aviso">{{ aviso }}</div>
{% endif %}

<form method="post" action="/admin/calculadora">
  <div class="card">
    <h3>1. Destino e Parâmetros do Caso (Consulta Automática via Internet)</h3>
    <div class="grid-4">
      <div>
        <label for="calc_cliente_id">Vincular a Cliente (opcional)</label>
        <select id="calc_cliente_id" name="cliente_id">
          <option value="">— Apenas simulação —</option>
          {% for cli in clientes_lista %}
            <option value="{{ cli.id }}" {{ 'selected' if cli.id == cliente_id_sel else '' }}>
              {{ cli.nome_razao or cli.pasta_nome }}
            </option>
          {% endfor %}
        </select>
      </div>
      <div>
        <label for="calc_modulo">Modalidade / Módulo</label>
        <select id="calc_modulo" name="modulo">
          {% for m in modulos %}
            <option value="{{ m }}" {{ 'selected' if m == form_calc.modulo else '' }}>{{ m }}</option>
          {% endfor %}
        </select>
      </div>
      <div>
        <label for="calc_cidade">Cidade onde será feito</label>
        <input id="calc_cidade" type="text" name="cidade" value="{{ form_calc.cidade }}" required />
      </div>
      <div>
        <label for="calc_uf">Estado (UF)</label>
        <input id="calc_uf" type="text" name="uf" value="{{ form_calc.uf }}" maxlength="2" required />
      </div>
    </div>

    <div class="grid-4" style="margin-top:12px;">
      <div>
        <label for="calc_bairro">Bairro (se Piracicaba)</label>
        <input id="calc_bairro" type="text" name="bairro" value="{{ form_calc.bairro }}" />
      </div>
      <div>
        <label for="calc_prazo">Prazo do Caso</label>
        <input id="calc_prazo" type="text" name="prazo" value="{{ form_calc.prazo }}" />
      </div>
      <div>
        <label for="calc_dias_campo">Dias Ativos de Campo</label>
        <input id="calc_dias_campo" type="number" min="1" max="120" name="dias_campo" value="{{ form_calc.dias_campo }}" />
      </div>
      <div>
        <label for="calc_arred">Arredondamento Comercial</label>
        <select id="calc_arred" name="modo_arredondamento">
          <option value="dezena" {{ 'selected' if form_calc.modo_arredondamento == 'dezena' else '' }}>Dezena (R$ 10)</option>
          <option value="centena" {{ 'selected' if form_calc.modo_arredondamento == 'centena' else '' }}>Centena (R$ 100)</option>
          <option value="exato" {{ 'selected' if form_calc.modo_arredondamento == 'exato' else '' }}>Exato (centavos)</option>
        </select>
      </div>
    </div>

    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:16px;">
      <button type="submit" name="acao" value="calcular" class="btn-prim">Calcular via Internet</button>
      <button type="submit" name="acao" value="aplicar_cliente" class="btn-ok">Calcular via Internet e Salvar na Proposta do Cliente</button>
    </div>
  </div>
</form>

<div class="card">
  <h3>2. Memória de Cálculo Automática (Internet + Regras Operacionais)</h3>
  <div class="resumo-linha">
    <span>Módulo Selecionado:</span>
    <strong>{{ det.modulo }}</strong>
  </div>
  <div class="resumo-linha">
    <span>Destino / Fonte da Rota:</span>
    <strong>{{ det.local }} ({{ det.fonte_rota }})</strong>
  </div>
  <div class="resumo-linha">
    <span>Distância de Ida (Base Piracicaba → {{ det.cidade }}):</span>
    <strong>{{ det.distancia_ida_km }} km ({{ 'Acima de 100 km — Hotel' if det.precisa_hotel else 'Até 100 km — Ida e volta diária' }})</strong>
  </div>
  <div class="resumo-linha">
    <span>Logística nos {{ det.dias_campo }} dia(s):</span>
    <strong>{{ det.modo_viagem }} — Total {{ det.distancia_total_km }} km rodados</strong>
  </div>
  <div class="resumo-linha">
    <span>Diárias Técnicas ({{ det.dias_campo }}d x {{ formatar_brl(det.valor_diaria_tecnica) }}/dia | {{ det.horas_totais }}h @ {{ formatar_brl(det.valor_hora_aplicado) }}/h):</span>
    <strong>{{ formatar_brl(det.custo_honorarios) }}</strong>
  </div>
  <div class="resumo-linha">
    <span>Periculosidade ({{ det.dias_campo }} dia(s) x {{ formatar_brl(det.periculosidade_dia) }}):</span>
    <strong>{{ formatar_brl(det.custo_periculosidade) }}</strong>
  </div>
  <div class="resumo-linha">
    <span>Combustível ({{ det.distancia_total_km }} km | {{ det.litros_estimados }} L @ {{ det.consumo_km_l }} km/L | {{ formatar_brl(det.preco_combustivel) }}/L):</span>
    <strong>{{ formatar_brl(det.custo_combustivel) }}</strong>
  </div>
  <div class="resumo-linha">
    <span>Pedágios (Base I+V {{ formatar_brl(det.pedagio_ida_volta) }} x {{ 1 if det.precisa_hotel else det.dias_campo }}):</span>
    <strong>{{ formatar_brl(det.custo_pedagios) }}</strong>
  </div>
  <div class="resumo-linha">
    <span>Hospedagem (> 100 km da base): {{ det.diarias_hotel_qtd }} diária(s) x {{ formatar_brl(det.valor_diaria_hotel) }}:</span>
    <strong>{{ formatar_brl(det.custo_hospedagem) }}</strong>
  </div>
  <div class="resumo-linha">
    <span>Passagem Aérea (Fora de SP):</span>
    <strong>{{ formatar_brl(det.custo_passagem_aerea) }}</strong>
  </div>
  <div class="resumo-linha">
    <span>Alimentação ({{ det.dias_campo }} dia(s) x {{ formatar_brl(det.almoco_dia) }}):</span>
    <strong>{{ formatar_brl(det.custo_alimentacao) }}</strong>
  </div>
  <div class="resumo-linha">
    <span>Total Bruto / Total Comercial (Exibido ao Cliente):</span>
    <span class="destaque-total">{{ formatar_brl(det.total_bruto) }} / {{ det.investimento_fmt }}</span>
  </div>
  <div class="resumo-linha">
    <span>Condição 50/50%:</span>
    <strong>{{ det.pagamento_fmt }}</strong>
  </div>
  {% if det.pracas %}
    <div style="margin-top:10px;font-size:12px;color:#94a3b8;">
      Pedágios identificados na rota: {{ det.pracas | join(', ') }}
    </div>
  {% endif %}
</div>
"""

ADMIN_CLIENTES_BODY = """
{% if aviso %}
  <div class="aviso">{{ aviso }}</div>
{% endif %}

<div class="card">
  <div class="cliente-topo" style="margin-bottom:12px;">
    <h3 style="margin:0;border:none;padding:0;">Área do Cliente — Gerar Link Padrão e Link Universal</h3>
    <a class="btn-ok" href="/admin/lista-clientes">Lista de clientes</a>
  </div>
  <p style="margin:0 0 10px; font-size:13px; color:#cbd5e1;">
    Escolha o módulo que será feito para gerar o <strong>link padrão</strong> (individual por cliente) ou o <strong>link universal</strong> (qualquer cliente pode acessar e iniciar as etapas).
  </p>
  <form method="post" action="/admin/gerar-link-cliente" class="grid-3" style="align-items:end;">
    <div>
      <label for="modulo_gerar_card">Módulo que será feito</label>
      <select id="modulo_gerar_card" name="modulo_inicial" onchange="sincronizarModuloFlutuante(this.value)">
        {% for m in modulos %}
          <option value="{{ m }}" {{ 'selected' if m == modulo_selecionado else '' }}>{{ m }}</option>
        {% endfor %}
      </select>
    </div>
    <div>
      <button type="submit" name="tipo_link" value="padrao" class="btn-prim" style="width:100%;">Gerar link padrão</button>
    </div>
    <div>
      <button type="submit" name="tipo_link" value="universal" class="btn-ok" style="width:100%;">Gerar link universal</button>
    </div>
  </form>

  <div class="link-box" style="margin-top:14px;border-color:#7dd3fc;">
    <div style="font-size:12px;font-weight:bold;color:#7dd3fc;text-transform:uppercase;">
      Link Universal Permanente (Qualquer Cliente — Módulo: {{ modulo_selecionado }})
    </div>
    <div style="font-size:12px;color:#94a3b8;margin-top:2px;">
      Cada cliente que abrir este link inicia suas etapas de forma independente no sistema.
    </div>
    <div class="link-row">
      <input id="link_univ_input" type="text" value="{{ link_universal }}" readonly />
      <button type="button" class="btn-sec" onclick="copiarCampo('link_univ_input')">Copiar universal</button>
      <a class="btn-ok" href="{{ link_universal }}" target="_blank">Abrir universal</a>
    </div>
  </div>

  {% if link_gerado %}
    <div class="link-box">
      <div class="link-convite-header">
        <img class="link-convite-logo" src="/logo-aic.jpg" alt="Logo A.I.C" />
        <div>
          <div class="link-convite-texto">Link padrão gerado — Acesse a área do cliente da A.I.C Agência de Investigação Charlie</div>
          <div style="font-size:12px;color:#7dd3fc;margin-top:2px;">Módulo inicial: <strong>{{ modulo_selecionado }}</strong></div>
        </div>
      </div>
      <div class="link-row">
        <input id="link_cli_input" type="text" value="{{ link_gerado }}" readonly />
        <button type="button" class="btn-sec" onclick="copiarCampo('link_cli_input')">Copiar padrão</button>
        <a class="btn-ok" href="{{ link_gerado }}" target="_blank">Abrir padrão</a>
      </div>
    </div>
  {% endif %}
</div>

<div id="controle_flutuante_link" class="controle-flutuante">
  <div class="controle-flutuante-topo">
    <span>GERAR LINK // MÓDULO</span>
    <button type="button" class="btn-mini" onclick="alternarControleFlutuante()">_</button>
  </div>
  <form id="corpo_controle_flutuante" class="controle-flutuante-corpo" method="post" action="/admin/gerar-link-cliente">
    <label for="modulo_flutuante">Módulo que será feito</label>
    <select id="modulo_flutuante" name="modulo_inicial" onchange="sincronizarModuloCard(this.value)" style="margin-bottom:10px;">
      {% for m in modulos %}
        <option value="{{ m }}" {{ 'selected' if m == modulo_selecionado else '' }}>{{ m }}</option>
      {% endfor %}
    </select>
    <button type="submit" name="tipo_link" value="padrao" class="btn-prim" style="width:100%;margin-bottom:8px;">Gerar link padrão</button>
    <button type="submit" name="tipo_link" value="universal" class="btn-ok" style="width:100%;">Gerar link universal</button>
  </form>
</div>

<div class="card">
  <h3>Pastas / Registros por Nome ou Razão Social (Expiração de 7 dias após postagem do relatório)</h3>
  {% if clientes %}
    {% for c in clientes %}
      <div class="cliente-box">
        <div class="cliente-topo">
          <div class="cliente-nome">
            Pasta: {{ c.pasta_nome }} — {{ c.nome_razao or 'Aguardando preenchimento do cliente' }}
          </div>
          <span class="btn-sec" style="padding:4px 10px; font-size:11px;">
            {{ 'Universal' if c.origem_universal else 'Padrão' }} | Módulo: {{ c.modulo or c.modulo_pre_selecionado or '-' }} | {{ c.ultima_atualizacao }}
          </span>
        </div>
        <div class="meta">
          Criado em: {{ c.criado_em }}
          | Proposta: {{ c.proposta.investimento if c.proposta else 'Pendente' }}
          | Prazo: {{ c.proposta.prazo_dias if c.proposta else '-' }}
          | Aceita: {{ 'Sim' if c.proposta_aceita else 'Não' }}
          | Contrato gerado: {{ 'Sim (dados do formulário apagados)' if c.contrato_gerado else 'Não' }}
          {% if c.contrato_assinado_arquivo %}
            | PDF assinado: {{ c.contrato_assinado_arquivo }} ({{ c.contrato_assinado_em }})
          {% endif %}
          {% if c.comprovante_arquivo %}
            | Comprovante: {{ c.comprovante_arquivo }} ({{ c.comprovante_em }})
          {% endif %}
          {% if c.relatorio_postado_em %}
            | Relatório postado em: {{ c.relatorio_postado_em }} (Exclui tudo em: {{ c.expira_em }})
          {% endif %}
        </div>
        <div class="acoes">
          <a class="btn-ok" href="/c/{{ c.token }}" target="_blank">Proposta</a>
          <a class="btn-sec" href="/admin/lista-clientes/{{ c.id }}">Detalhes cliente</a>
          <a class="btn-sec" href="/admin/calculadora?cliente_id={{ c.id }}">Calculadora</a>
          <a class="btn-sec" href="/admin/contratos?cliente_id={{ c.id }}">Contrato</a>
          {% if c.contrato_assinado_arquivo %}
            <a class="btn-ok" href="/admin/cliente/{{ c.id }}/contrato-assinado">Baixar PDF assinado</a>
          {% endif %}
          {% if c.comprovante_arquivo %}
            <a class="btn-ok" href="/admin/cliente/{{ c.id }}/comprovante">Baixar comprovante</a>
          {% endif %}
          <a class="btn-prim" href="/admin/cliente/{{ c.id }}/relatorio">Inserir relatório</a>
          <form method="post" action="/admin/cliente/{{ c.id }}/excluir" style="margin:0;">
            <button type="submit" class="btn-del">Excluir agora</button>
          </form>
        </div>
      </div>
    {% endfor %}
  {% else %}
    <p style="margin:0; font-size:13px; color:#94a3b8;">Nenhum cliente registrado no momento.</p>
  {% endif %}
</div>

<script>
  function sincronizarModuloFlutuante(val) {
    const f = document.getElementById("modulo_flutuante");
    if (f) f.value = val;
  }

  function sincronizarModuloCard(val) {
    const c = document.getElementById("modulo_gerar_card");
    if (c) c.value = val;
  }

  function alternarControleFlutuante() {
    const corpo = document.getElementById("corpo_controle_flutuante");
    if (!corpo) return;
    corpo.style.display = corpo.style.display === "none" ? "block" : "none";
  }

  function copiarCampo(idElem) {
    const inp = document.getElementById(idElem);
    if (!inp) return;
    navigator.clipboard.writeText(inp.value).catch(() => { inp.select(); document.execCommand("copy"); });
  }
</script>
"""

ADMIN_INSERIR_RELATORIO_BODY = """
{% if aviso %}
  <div class="aviso">{{ aviso }}</div>
{% endif %}
<div class="card">
  <h3>Inserir Relatório em PDF — {{ cliente.nome_razao or cliente.pasta_nome }}</h3>
  <p style="margin:0 0 12px; font-size:13px; color:#cbd5e1;">
    Pasta: <strong>{{ cliente.pasta_nome }}</strong> | Prazo do caso: <strong>{{ cliente.proposta.prazo_dias if cliente.proposta else '20 dias corridos' }}</strong>.
    Após postar o relatório, ele fica disponível para o cliente baixar por <strong>7 dias</strong> e depois todos os dados do cliente são excluídos.
  </p>
  <form method="post" action="/admin/cliente/{{ cliente.id }}/relatorio" enctype="multipart/form-data">
    <label for="arquivo_relatorio">Selecionar Relatório (PDF)</label>
    <input id="arquivo_relatorio" type="file" name="arquivo_relatorio" accept="application/pdf,.pdf" required style="margin-bottom:14px;" />
    <button type="submit" class="btn-submit">POSTAR RELATÓRIO E INICIAR CONTAGEM DE 7 DIAS</button>
  </form>
</div>
"""

ADMIN_CONTRATOS_BODY = """
<form method="post" action="/admin/gerar-contrato">
  <input type="hidden" name="cliente_id" value="{{ cliente_id or '' }}" />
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
    <h3>1. Qualificação do Contratante</h3>
    <div class="grid-2">
      <div><label>Razão Social / Nome Completo</label><input type="text" name="razao_social" value="{{ dados_form.razao_social }}" required /></div>
      <div><label>CNPJ / CPF</label><input type="text" name="cnpj_cpf" value="{{ dados_form.cnpj_cpf }}" /></div>
      <div><label>Inscrição Estadual</label><input type="text" name="inscricao_estadual" value="{{ dados_form.inscricao_estadual }}" /></div>
      <div><label>Logradouro e Número</label><input type="text" name="logradouro" value="{{ dados_form.logradouro }}" /></div>
      <div><label>Bairro</label><input type="text" name="bairro" value="{{ dados_form.bairro }}" /></div>
      <div><label>Cidade / UF</label><input type="text" name="cidade_uf" value="{{ dados_form.cidade_uf or 'Piracicaba/SP' }}" /></div>
      <div><label>CEP</label><input type="text" name="cep" value="{{ dados_form.cep }}" /></div>
      <div><label>Telefone / WhatsApp</label><input type="text" name="telefone" value="{{ dados_form.telefone }}" /></div>
      <div><label>E-mail</label><input type="email" name="email" value="{{ dados_form.email }}" /></div>
    </div>
  </div>
  <div class="card">
    <h3>2. Representante Legal (se PJ)</h3>
    <div class="grid-2">
      <div><label>Nome Completo</label><input type="text" name="rep_nome" value="{{ dados_form.rep_nome }}" /></div>
      <div><label>Cargo / Função</label><input type="text" name="rep_cargo" value="{{ dados_form.rep_cargo }}" /></div>
      <div><label>Nacionalidade</label><input type="text" name="rep_nacionalidade" value="{{ dados_form.rep_nacionalidade or 'brasileiro(a)' }}" /></div>
      <div><label>Estado Civil</label><input type="text" name="rep_estado_civil" value="{{ dados_form.rep_estado_civil }}" /></div>
      <div><label>Profissão</label><input type="text" name="rep_profissao" value="{{ dados_form.rep_profissao }}" /></div>
      <div><label>CPF</label><input type="text" name="rep_cpf" value="{{ dados_form.rep_cpf }}" /></div>
      <div><label>RG</label><input type="text" name="rep_rg" value="{{ dados_form.rep_rg }}" /></div>
    </div>
  </div>
  <div class="card">
    <h3>3. Investigado / Objeto, Prazo, Valor e Foro</h3>
    <div class="grid-3">
      <div><label>Nome Completo do Investigado *</label><input type="text" name="investigado_nome" value="{{ dados_form.investigado_nome }}" required /></div>
      <div><label>Telefone do Investigado (opcional)</label><input type="text" name="investigado_telefone" value="{{ dados_form.investigado_telefone }}" placeholder="Opcional" /></div>
      <div><label>CPF do Investigado (opcional)</label><input type="text" name="investigado_cpf" value="{{ dados_form.investigado_cpf }}" placeholder="Opcional" /></div>
    </div>
    <div class="grid-2" style="margin-top:12px;">
      <div><label>Alvo / Investigado(a) ou Bem (resumo)</label><input type="text" name="alvo_bem" value="{{ dados_form.alvo_bem }}" /></div>
      <div><label>Valor Total Líquido R$</label><input type="text" name="valor_total" value="{{ dados_form.valor_total }}" /></div>
    </div>
    <div class="grid-3" style="margin-top:12px;">
      <div><label>Diárias</label><input type="text" name="diarias_ativas" value="{{ dados_form.diarias_ativas or '7 diárias alternadas' }}" /></div>
      <div><label>Prazo</label><input type="text" name="prazo_dias" value="{{ dados_form.prazo_dias or '20 dias corridos' }}" /></div>
      <div><label>Turno / Carga</label><input type="text" name="carga_diaria" value="{{ dados_form.carga_diaria or 'até 8 horas por turno' }}" /></div>
    </div>
    <div class="grid-2" style="margin-top:12px;">
      <div><label>Foro</label><input type="text" name="foro" value="{{ dados_form.foro or 'Piracicaba/SP' }}" /></div>
      <div><label>Observações</label><input type="text" name="observacoes_contrato" value="{{ dados_form.observacoes_contrato }}" /></div>
    </div>
  </div>
  <button class="btn-submit" type="submit">SALVAR E GERAR CONTRATO EM PDF</button>
</form>
"""

ADMIN_RELATORIOS_BODY = """
<form id="form-relatorio" method="post" action="/admin/gerar-relatorio" enctype="multipart/form-data">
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
    <h3>1. Ficha Técnica</h3>
    <div class="grid-2">
      <div><label>Contratante / Razão Social</label><input type="text" name="contratante" required /></div>
      <div><label>CNPJ / CPF</label><input type="text" name="doc_contratante" /></div>
      <div><label>Representante Legal</label><input type="text" name="rep_legal" /></div>
      <div><label>Alvo / Investigado(a) / Objeto</label><input type="text" name="alvo_objeto" required /></div>
      <div><label>Período Apurado</label><input type="text" name="periodo_diligencias" /></div>
      <div><label>Protocolo Interno (opcional)</label><input type="text" name="protocolo_custom" /></div>
    </div>
  </div>
  <div class="card">
    <h3>3. Relato Circunstanciado</h3>
    <textarea name="relato" rows="8" required>{{ texto_padrao }}</textarea>
  </div>
  <div class="card">
    <h3>5. Pranchas de Evidências Fotográficas (2 Fotos por Folha)</h3>
    <div id="pranchas-container"></div>
    <button type="button" class="btn-ok" style="width:100%;margin-bottom:10px;" onclick="adicionarPaginaFotos()">+ INSERIR NOVA FOLHA (2 FOTOS)</button>
  </div>
  <button class="btn-submit" type="submit">SALVAR E GERAR RELATÓRIO TÉCNICO EM PDF</button>
</form>
<script>
  let numeroPrancha = 0, contadorFotos = 0;
  function criarBlocoFoto(indiceFoto, folhaNum, posNum) {
    const div = document.createElement("div");
    div.style.cssText = "background:#091222;border:1px solid #1e293b;border-radius:6px;padding:10px;margin-bottom:10px;";
    div.innerHTML = `
      <div style="font-size:13px;font-weight:bold;color:#38bdf8;margin-bottom:8px;">Registro ${folhaNum}.${posNum} (Foto ${indiceFoto})</div>
      <div class="grid-2">
        <div><label>Imagem</label><input type="file" name="foto_${indiceFoto}" accept="image/*" /></div>
        <div><label>Data / Hora / Endereço</label><input type="text" name="data_hora_${indiceFoto}" /></div>
      </div>`;
    return div;
  }
  function adicionarPaginaFotos() {
    numeroPrancha += 1;
    const f1 = contadorFotos + 1, f2 = contadorFotos + 2;
    contadorFotos += 2;
    const c = document.getElementById("pranchas-container");
    c.appendChild(criarBlocoFoto(f1, numeroPrancha, 1));
    c.appendChild(criarBlocoFoto(f2, numeroPrancha, 2));
  }
  adicionarPaginaFotos();
</script>
"""

# ==============================================================================
# TEMPLATES HTML — ÁREA DO CLIENTE
# ==============================================================================

CLIENTE_BASE = """<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Acesse a área do cliente da A.I.C Agência de Investigação Charlie</title>
  <meta name="description" content="Acesse a área do cliente da A.I.C Agência de Investigação Charlie" />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="A.I.C Agência de Investigação Charlie" />
  <meta property="og:title" content="Acesse a área do cliente da A.I.C Agência de Investigação Charlie" />
  <meta property="og:description" content="Acesse a área do cliente da A.I.C Agência de Investigação Charlie" />
  <meta property="og:image" content="{{ og_image_url }}" />
  <meta property="og:image:secure_url" content="{{ og_image_url }}" />
  <meta property="og:image:type" content="image/jpeg" />
  <meta property="og:url" content="{{ og_page_url }}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="Acesse a área do cliente da A.I.C Agência de Investigação Charlie" />
  <meta name="twitter:description" content="Acesse a área do cliente da A.I.C Agência de Investigação Charlie" />
  <meta name="twitter:image" content="{{ og_image_url }}" />
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: "Segoe UI", Arial, sans-serif;
      background: linear-gradient(180deg, #030712 0%, #061024 60%, #030712 100%);
      color: #e2f1ff; min-height: 100vh; padding: 20px 14px 40px; position: relative;
    }
    .marca-dagua-aic {
      position: fixed;
      inset: 0;
      z-index: 1;
      pointer-events: none;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }
    .marca-dagua-aic img {
      width: min(440px, 70vw);
      max-height: 70vh;
      object-fit: contain;
      opacity: 0.12;
      filter: grayscale(15%) contrast(1.08);
      user-select: none;
    }
    .wrap { max-width: 760px; margin: 0 auto; position: relative; z-index: 2; }
    .topbar {
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
      background: rgba(7, 17, 36, 0.84); border: 1px solid rgba(0, 229, 255, 0.35);
      border-radius: 12px; padding: 14px 18px; margin-bottom: 16px;
    }
    .brand { font-size: 20px; font-weight: 800; color: #00e5ff; letter-spacing: 2px; }
    .sub { font-size: 11px; color: #7dd3fc; }
    .btn-wpp-aic {
      background: #128c7e; color: #ffffff; border: 1px solid #25d366;
      padding: 10px 15px; border-radius: 8px; text-decoration: none; font-weight: 700; font-size: 13px;
      display: inline-block; cursor: pointer;
    }
    .banner-topo-proposta {
      background: linear-gradient(90deg, rgba(2, 132, 199, 0.28), rgba(0, 184, 212, 0.22));
      border: 1px solid #00e5ff;
      border-radius: 10px;
      padding: 12px 16px;
      margin-bottom: 14px;
      text-align: center;
      font-size: 14px;
      font-weight: 700;
      color: #f8fafc;
      letter-spacing: 0.3px;
    }
    .card {
      background: rgba(7, 17, 36, 0.78); border: 1px solid rgba(0, 229, 255, 0.32);
      border-radius: 12px; padding: 20px; margin-bottom: 16px;
    }
    h2 { margin: 0 0 10px; font-size: 16px; color: #00e5ff; }
    h3.sec-prop {
      margin: 18px 0 10px; padding-top: 14px; border-top: 1px solid rgba(56, 189, 248, 0.25);
      font-size: 14px; text-transform: uppercase; letter-spacing: 0.6px; color: #7dd3fc;
    }
    .lista-incluso {
      margin: 0; padding: 0; list-style: none;
    }
    .lista-incluso li {
      padding: 7px 0; border-bottom: 1px solid rgba(30, 58, 95, 0.55);
      font-size: 14px; color: #e2f1ff;
    }
    .lista-incluso li:last-child { border-bottom: none; }
    .pilar-item {
      background: rgba(3, 10, 24, 0.72); border: 1px solid rgba(30, 58, 95, 0.85);
      border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; font-size: 13.5px; line-height: 1.45;
    }
    .pilar-item strong { color: #00e5ff; }
    .assinatura-box {
      margin-top: 16px; padding: 14px; border-radius: 10px;
      background: rgba(2, 132, 199, 0.12); border: 1px solid rgba(0, 229, 255, 0.35);
      font-size: 13px; line-height: 1.55; color: #e0f2fe;
    }
    .info-box {
      background: rgba(3, 10, 24, 0.76); border: 1px solid rgba(30, 58, 95, 0.9);
      border-left: 3px solid #00e5ff; border-radius: 8px; padding: 10px 14px; margin-bottom: 10px;
    }
    .lbl { font-size: 11px; text-transform: uppercase; color: #38bdf8; font-weight: 700; margin-bottom: 3px; }
    .val { font-size: 14px; color: #f8fafc; }
    .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
    .grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
    label { display: block; font-size: 12px; color: #bae6fd; margin-bottom: 4px; }
    input, select {
      width: 100%; padding: 10px; border-radius: 8px; border: 1px solid #1e3a5f;
      background: #040d1e; color: #f8fafc; font-size: 14px;
    }
    select option {
      background: #040d1e;
      color: #f8fafc;
    }
    .btn-calc {
      width: 100%; padding: 13px; margin-top: 14px; border-radius: 8px;
      border: 1px solid #00e5ff; background: linear-gradient(90deg, #0284c7, #00b8d4);
      color: #fff; font-size: 15px; font-weight: 800; cursor: pointer;
    }
    .btn-acao {
      display: inline-block; padding: 12px 16px; border-radius: 8px; text-decoration: none;
      font-weight: 700; font-size: 14px; border: 1px solid #00e5ff; background: #0284c7; color: #fff; cursor: pointer;
    }
    .btn-sec {
      display: inline-block; padding: 12px 16px; border-radius: 8px; text-decoration: none;
      font-weight: 700; font-size: 14px; border: 1px solid #38bdf8; background: rgba(2,132,199,0.2); color: #7dd3fc; cursor: pointer;
    }
    .alerta-lembrete {
      background: rgba(2, 132, 199, 0.2); border: 1px solid #00e5ff; border-radius: 10px;
      padding: 14px; margin-bottom: 16px; color: #e0f2fe; font-size: 14px; line-height: 1.5;
    }
    @media (max-width: 640px) { .grid-2, .grid-3 { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <div class="marca-dagua-aic" aria-hidden="true">
    <img src="/logo-aic.jpg" alt="" />
  </div>
  <div class="wrap">
    <div class="topbar">
      <div>
        <div class="brand">A.I.C</div>
        <div class="sub">Agência de Investigação Charlie // Data ativa: {{ data_atual }}</div>
      </div>
      <a class="btn-wpp-aic" href="{{ whatsapp_aic_url }}" target="_blank" rel="noopener noreferrer">
        Falar com A.I.C
      </a>
    </div>
    {{ miolo | safe }}
  </div>
</body>
</html>
"""

CLIENTE_PROPOSTA_BODY = """
{% if not proposta %}
  <div class="banner-topo-proposta">
    aproveite agora o valor de fim de ano com 30% de desconto.
  </div>
  <div class="card">
    <h2>Solicitar Orçamento e Proposta</h2>
    <p style="font-size:13px;color:#bae6fd;margin:0 0 14px;">
      <strong>Levantamento de Dados</strong> e <strong>Pesquisa de Antecedentes</strong> não precisam de trabalho de campo: valor fixo de <strong>R$ 500,00</strong> e entrega em <strong>48 horas</strong>.
    </p>
    <form method="post" action="/c/{{ token }}/calcular">
      <div class="grid-2">
        <div>
          <label for="nome_razao">Seu Nome Completo ou Razão Social</label>
          <input id="nome_razao" type="text" name="nome_razao" required />
        </div>
        <div>
          <label for="modulo">Modalidade / Área</label>
          <select id="modulo" name="modulo" onchange="atualizarCamposModalidade()" style="display:block;width:100%;min-height:42px;background:#040d1e;color:#f8fafc;">
            {% for m in modulos %}
              <option value="{{ m }}" style="background:#040d1e;color:#f8fafc;" {{ 'selected' if m == modulo_inicial else '' }}>{{ m }}</option>
            {% endfor %}
          </select>
        </div>
      </div>

      <div id="bloco_sem_campo" style="margin-top:12px;padding:12px;border-radius:8px;background:rgba(2,132,199,0.14);border:1px solid #38bdf8;">
        <div style="font-size:13px;color:#e0f2fe;">
          <strong>Modalidade sem trabalho de campo:</strong> Valor de <strong>R$ 500,00</strong> e prazo de entrega de <strong>48 horas</strong>. Na próxima etapa será obrigatório informar o <strong>Nome completo</strong> do investigado (com <strong>Telefone</strong> e <strong>CPF</strong> opcionais).
        </div>
      </div>

      <div id="bloco_com_campo" class="grid-2" style="margin-top:12px;">
        <div>
          <label for="cidade">Cidade onde será feito</label>
          <input id="cidade" type="text" name="cidade" oninput="toggleBairro()" />
        </div>
        <div>
          <label for="estado">Estado (UF)</label>
          <select id="estado" name="estado">
            <option value="SP" selected>SP — São Paulo</option>
            <option value="AC">AC — Acre</option>
            <option value="AL">AL — Alagoas</option>
            <option value="AP">AP — Amapá</option>
            <option value="AM">AM — Amazonas</option>
            <option value="BA">BA — Bahia</option>
            <option value="CE">CE — Ceará</option>
            <option value="DF">DF — Distrito Federal</option>
            <option value="ES">ES — Espírito Santo</option>
            <option value="GO">GO — Goiás</option>
            <option value="MA">MA — Maranhão</option>
            <option value="MT">MT — Mato Grosso</option>
            <option value="MS">MS — Mato Grosso do Sul</option>
            <option value="MG">MG — Minas Gerais</option>
            <option value="PA">PA — Pará</option>
            <option value="PB">PB — Paraíba</option>
            <option value="PR">PR — Paraná</option>
            <option value="PE">PE — Pernambuco</option>
            <option value="PI">PI — Piauí</option>
            <option value="RJ">RJ — Rio de Janeiro</option>
            <option value="RN">RN — Rio Grande do Norte</option>
            <option value="RS">RS — Rio Grande do Sul</option>
            <option value="RO">RO — Rondônia</option>
            <option value="RR">RR — Roraima</option>
            <option value="SC">SC — Santa Catarina</option>
            <option value="SE">SE — Sergipe</option>
            <option value="TO">TO — Tocantins</option>
          </select>
        </div>
        <div id="bloco_bairro">
          <label for="bairro">Bairro (se for em Piracicaba)</label>
          <input id="bairro" type="text" name="bairro" placeholder="Ex.: Centro, Cidade Jardim..." />
        </div>
        <div>
          <label for="prazo">Prazo que precisa que seja feito (dias corridos)</label>
          <input id="prazo" type="text" name="prazo" placeholder="Ex.: 20 dias corridos ou 15" />
        </div>
      </div>

      <button type="submit" class="btn-calc">Calcular orçamento</button>
    </form>
  </div>
  <script>
    const modulosSemCampo = new Set(["Levantamento de Dados", "Pesquisa de Antecedentes", "Antecedentes Criminais"]);

    function toggleBairro() {
      const c = (document.getElementById("cidade").value || "").trim().toLowerCase();
      const b = document.getElementById("bloco_bairro");
      if (b) b.style.display = c.includes("piracicaba") ? "block" : "none";
    }

    function atualizarCamposModalidade() {
      const mod = document.getElementById("modulo").value;
      const semCampo = modulosSemCampo.has(mod);
      const blocoSem = document.getElementById("bloco_sem_campo");
      const blocoCom = document.getElementById("bloco_com_campo");
      const inpCidade = document.getElementById("cidade");
      const inpPrazo = document.getElementById("prazo");

      if (blocoSem) blocoSem.style.display = semCampo ? "block" : "none";
      if (blocoCom) blocoCom.style.display = semCampo ? "none" : "grid";
      if (inpCidade) inpCidade.required = !semCampo;
      if (inpPrazo) inpPrazo.required = !semCampo;
      if (!semCampo) toggleBairro();
    }

    atualizarCamposModalidade();
  </script>
{% else %}
  <div class="card">
    <h2>Proposta de Serviços</h2>

    <h3 class="sec-prop" style="margin-top:8px;padding-top:4px;border-top:none;">Dados Cadastrais Iniciais</h3>
    <div class="info-box"><div class="lbl">Nome / Razão Social</div><div class="val">{{ proposta.cliente or cliente.nome_razao or 'Não informado' }}</div></div>
    <div class="info-box"><div class="lbl">Modalidade</div><div class="val">{{ proposta.modulo }}</div></div>
    <div class="info-box"><div class="lbl">Local / Execução</div><div class="val">{{ proposta.local }}</div></div>
    <div class="info-box"><div class="lbl">Prazo</div><div class="val">{{ proposta.prazo_dias }}</div></div>
    <div class="info-box"><div class="lbl">Orçamento Gerado em</div><div class="val">{{ proposta.calculado_em }}</div></div>

    <h3 class="sec-prop">O Que Está Incluso</h3>
    <ul class="lista-incluso">
      {% for item in proposta.incluso %}
        <li>• {{ item }}</li>
      {% endfor %}
    </ul>

    <h3 class="sec-prop">Investimento e Condições de Pagamento</h3>
    {% if proposta.desconto_aplicado %}
      <div class="info-box">
        <div class="lbl">Valor Normal da Proposta</div>
        <div class="val" style="text-decoration:line-through;color:#94a3b8;">{{ proposta.valor_real_fmt }}</div>
      </div>
      <div class="info-box">
        <div class="lbl">Desconto de Fim de Ano (30% OFF)</div>
        <div class="val" style="color:#34d399;font-weight:700;">- {{ proposta.valor_desconto_fmt }}</div>
      </div>
    {% endif %}
    <div class="info-box">
      <div class="lbl">Valor Total</div>
      <div class="val" style="color:#00e5ff;font-size:18px;font-weight:800;">{{ proposta.investimento }}</div>
    </div>
    <div class="info-box">
      <div class="lbl">Condições de Pagamento</div>
      <div class="val">{{ proposta.pagamento }}</div>
    </div>

    <h3 class="sec-prop">Por Que Contratar a A.I.C — Agência de Investigação Charlie</h3>
    <p style="font-size:13.5px;line-height:1.5;color:#e2f1ff;margin:0 0 10px;">
      Quando a decisão exige clareza e segurança, improviso custa caro. A A.I.C — Agência de Investigação Charlie atua com cumprimento rigoroso das leis, atuação firme na discrição e foco em evidências objetivas para proteger seus interesses do início ao fim.
    </p>
    <div class="pilar-item"><strong>Cumprimento rigoroso das leis:</strong> apuração conduzida dentro da legalidade, com métodos lícitos e ética profissional.</div>
    <div class="pilar-item"><strong>Atuação firme na discrição:</strong> postura reservada e criteriosa em campo para evitar exposição ou alertas indevidos.</div>
    <div class="pilar-item"><strong>Provas organizadas e claras:</strong> registros técnicos e relatório circunstanciado prontos para orientar suas próximas decisões.</div>

    <div class="assinatura-box">
      <strong>Robert Moises Eduardo da Silva</strong><br />
      A.I.C — Agência de Investigação Charlie &nbsp;|&nbsp; I.M.: 687906<br />
      E-mail: charlie.investigacaosp@gmail.com &nbsp;|&nbsp; Telefone/WhatsApp: (19) 99025-6320
    </div>

    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:18px;">
      <a class="btn-sec" href="/c/{{ token }}/proposta.pdf" target="_blank">Baixar Proposta em PDF</a>
      {% if not cliente.proposta_aceita %}
        <form method="post" action="/c/{{ token }}/aceitar-proposta" style="margin:0;">
          <button type="submit" class="btn-acao">Aceitar Proposta</button>
        </form>
      {% else %}
        <a class="btn-acao" href="/c/{{ token }}/formulario">Prosseguir para o Formulário do Contrato</a>
      {% endif %}
    </div>
  </div>
{% endif %}
"""

CLIENTE_FORMULARIO_BODY = """
<div class="card">
  <h2>Formulário para Geração do Contrato</h2>
  {% if cliente.contrato_gerado and not cliente.formulario_dados %}
    <div class="alerta-lembrete">
      Este contrato já foi gerado e os dados digitados no formulário foram removidos por segurança.
      Se precisar gerar novamente, preencha os campos abaixo.
    </div>
  {% endif %}
  <form method="post" action="/c/{{ token }}/formulario">
    <div class="grid-2">
      <div><label>Nome Completo ou Razão Social *</label><input type="text" name="razao_social" value="{{ form.razao_social }}" required /></div>
      <div><label>CPF ou CNPJ *</label><input type="text" name="cnpj_cpf" value="{{ form.cnpj_cpf }}" required /></div>
      <div><label>Telefone / WhatsApp *</label><input type="text" name="telefone" value="{{ form.telefone }}" required /></div>
      <div><label>E-mail *</label><input type="email" name="email" value="{{ form.email }}" required /></div>
      <div><label>Endereço Completo (Rua, Número) *</label><input type="text" name="logradouro" value="{{ form.logradouro }}" required /></div>
      <div><label>Bairro *</label><input type="text" name="bairro" value="{{ form.bairro }}" required /></div>
      <div><label>Cidade / UF *</label><input type="text" name="cidade_uf" value="{{ form.cidade_uf }}" required /></div>
      <div><label>CEP *</label><input type="text" name="cep" value="{{ form.cep }}" required /></div>
    </div>
    <div class="grid-3" style="margin-top:12px;">
      <div><label>Nome Completo do Investigado *</label><input type="text" name="investigado_nome" value="{{ form.investigado_nome }}" required /></div>
      <div><label>Telefone do Investigado (opcional)</label><input type="text" name="investigado_telefone" value="{{ form.investigado_telefone }}" placeholder="Opcional" /></div>
      <div><label>CPF do Investigado (opcional)</label><input type="text" name="investigado_cpf" value="{{ form.investigado_cpf }}" placeholder="Opcional" /></div>
    </div>
    <div class="grid-2" style="margin-top:12px;">
      <div><label>Representante Legal (se empresa)</label><input type="text" name="rep_nome" value="{{ form.rep_nome }}" /></div>
      <div><label>CPF do Representante Legal (se empresa)</label><input type="text" name="rep_cpf" value="{{ form.rep_cpf }}" /></div>
    </div>
    <button type="submit" class="btn-calc">Gerar Contrato em PDF</button>
  </form>
</div>
"""

CLIENTE_CONTRATO_BODY = """
<div class="alerta-lembrete">
  <strong>Atenção:</strong> após baixar o contrato, assine o documento e envie o <strong>contrato assinado</strong> e o <strong>comprovante de pagamento</strong> aqui na área do cliente.
  Assim que o prazo do caso for concluído, o relatório ficará disponível para download aqui nesta mesma página.
</div>
<div class="card">
  <h2>Contrato de Prestação de Serviços</h2>
  <p style="font-size:14px;color:#cbd5e1;">
    Cliente: <strong>{{ cliente.nome_razao }}</strong><br />
    Modalidade: <strong>{{ proposta.modulo }}</strong><br />
    Prazo do caso: <strong>{{ proposta.prazo_dias }}</strong><br />
    Valor total: <strong>{{ proposta.investimento }}</strong>
  </p>
  <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:14px;">
    <a class="btn-acao" href="/c/{{ token }}/contrato.pdf" target="_blank">Baixar Contrato em PDF</a>
    <a class="btn-sec" href="/c/{{ token }}/documentos">Enviar Contrato Assinado e Comprovante</a>
  </div>
</div>
"""

CLIENTE_DOCUMENTOS_BODY = """
{% if aviso %}
  <div class="alerta-lembrete">{{ aviso }}</div>
{% endif %}
<div class="card">
  <h2>Enviar Contrato Assinado e Comprovante de Pagamento</h2>
  <p style="font-size:13px;color:#bae6fd;margin:0 0 14px;">
    Envie o <strong>contrato assinado</strong> e o <strong>comprovante de pagamento</strong> (50% de sinal via Pix).
    Após o envio, o caso segue em andamento e o relatório será liberado assim que o prazo for concluído e postado pela agência.
  </p>

  <div class="info-box" style="margin-bottom:16px;">
    <div class="lbl">Dados para Pagamento via PIX (Sinal de 50%)</div>
    <div class="val" style="margin-bottom:4px;">
      Chave PIX (Telefone): <strong>{{ chave_pix }}</strong> &nbsp;|&nbsp; Valor do Sinal (50%): <strong>{{ valor_sinal_fmt }}</strong>
    </div>
    <div class="val" style="font-size:12px;color:#cbd5e1;margin-bottom:8px;">
      Recebedor: {{ recebedor_pix }} — {{ cidade_pix }}
    </div>
    <label for="pix_copia_cola_input" style="margin-bottom:4px;">PIX Copia e Cola (referente ao sinal de 50%)</label>
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <input id="pix_copia_cola_input" type="text" value="{{ pix_copia_cola }}" readonly style="flex:1;min-width:220px;font-size:12px;" />
      <button type="button" class="btn-sec" style="padding:9px 14px;font-size:13px;" onclick="copiarPixCopiaCola()">Copiar PIX</button>
    </div>
  </div>

  <form method="post" action="/c/{{ token }}/documentos" enctype="multipart/form-data">
    <div class="grid-2">
      <div>
        <label for="contrato_assinado">Contrato Assinado (PDF ou imagem)</label>
        <input id="contrato_assinado" type="file" name="contrato_assinado" accept="application/pdf,image/*" />
        {% if cliente.contrato_assinado_arquivo %}
          <div style="font-size:12px;color:#38bdf8;margin-top:6px;">Enviado: {{ cliente.contrato_assinado_arquivo }} ({{ cliente.contrato_assinado_em }})</div>
        {% endif %}
      </div>
      <div>
        <label for="comprovante_pagamento">Comprovante de Pagamento (PDF ou imagem)</label>
        <input id="comprovante_pagamento" type="file" name="comprovante_pagamento" accept="application/pdf,image/*" />
        {% if cliente.comprovante_arquivo %}
          <div style="font-size:12px;color:#38bdf8;margin-top:6px;">Enviado: {{ cliente.comprovante_arquivo }} ({{ cliente.comprovante_em }})</div>
        {% endif %}
      </div>
    </div>
    <button type="submit" class="btn-calc">Enviar Documentos</button>
  </form>
  <div style="margin-top:16px;">
    <a class="btn-sec" href="/c/{{ token }}/relatorio">Ir para Status e Download do Relatório</a>
  </div>
</div>
<script>
  function copiarPixCopiaCola() {
    const el = document.getElementById("pix_copia_cola_input");
    if (!el) return;
    navigator.clipboard.writeText(el.value).catch(() => { el.select(); document.execCommand("copy"); });
  }
</script>
"""

CLIENTE_RELATORIO_BODY = """
<div class="card">
  <h2>Relatório da Investigação</h2>
  <div class="info-box"><div class="lbl">Prazo do Caso</div><div class="val">{{ rel.prazo_label }}</div></div>
  <div class="info-box"><div class="lbl">Previsão de Liberação</div><div class="val">{{ rel.data_liberacao_prevista }}</div></div>
  {% if rel.relatorio_disponivel %}
    <div class="alerta-lembrete">
      Seu relatório está disponível para download.
      {% if rel.expira_em %}
        Atenção: todos os dados e arquivos desta área serão excluídos automaticamente em <strong>{{ rel.expira_em }}</strong> (prazo de 7 dias).
      {% endif %}
    </div>
    <a class="btn-acao" href="/c/{{ token }}/relatorio.pdf">Baixar Relatório em PDF</a>
  {% elif rel.tem_arquivo_relatorio and not rel.prazo_cumprido %}
    <div class="alerta-lembrete">
      O relatório já foi inserido pela agência, mas será liberado para download após o prazo de <strong>{{ rel.prazo_label }}</strong>
      (previsão: <strong>{{ rel.data_liberacao_prevista }}</strong> — restam cerca de <strong>{{ rel.horas_restantes }}h</strong>).
    </div>
  {% else %}
    <div class="alerta-lembrete">
      Investigação em andamento. O relatório ficará disponível aqui após a conclusão do prazo de <strong>{{ rel.prazo_label }}</strong>
      (previsão: <strong>{{ rel.data_liberacao_prevista }}</strong>) e postagem pela agência.
    </div>
  {% endif %}
</div>
"""


def _render_admin_page(aba: str, conteudo_html: str) -> str:
    return render_template_string(HTML_ADMIN_BASE, aba=aba, conteudo=conteudo_html)


def _render_cliente_page(cliente: dict, miolo_html: str) -> str:
    token = cliente.get("token", "")
    base_url = request.host_url.rstrip("/")
    og_page_url = f"{base_url}/c/{token}" if token else f"{base_url}/"
    og_image_url = f"{base_url}/logo-aic.jpg"
    return render_template_string(
        CLIENTE_BASE,
        data_atual=agora_br().strftime("%d/%m/%Y %H:%M"),
        whatsapp_aic_url=WHATSAPP_AIC_URL,
        og_page_url=og_page_url,
        og_image_url=og_image_url,
        miolo=miolo_html,
    )


# ==============================================================================
# ROTAS PÚBLICAS E ÁREA DO CLIENTE
# ==============================================================================


@app.route("/logo-aic.jpg")
def logo_aic_imagem():
    if os.path.exists(CAMINHO_LOGO):
        return send_file(CAMINHO_LOGO, mimetype="image/jpeg")
    return "Logo não encontrado", 404


@app.route("/")
def index_publico():
    if admin_autenticado():
        return redirect(url_for("admin_clientes"))
    return redirect(url_for("login_admin"))


@app.route("/c/universal")
def portal_cliente_universal():
    modulo_param = request.args.get("modulo") or "Levantamento de Dados"
    novo_reg = criar_novo_link_cliente(modulo_inicial=modulo_param, origem_universal=True)
    return redirect(url_for("portal_cliente", token=novo_reg["token"]))


@app.route("/c/<token>")
def portal_cliente(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente:
        return "Link inválido ou expirado.", 404
    modulo_pre = cliente.get("modulo_pre_selecionado") or cliente.get("modulo") or "Levantamento de Dados"
    miolo = render_template_string(
        CLIENTE_PROPOSTA_BODY,
        token=token,
        cliente=cliente,
        proposta=cliente.get("proposta"),
        modulos=MODULOS,
        modulo_inicial=modulo_pre,
    )
    return _render_cliente_page(cliente, miolo)


@app.route("/c/<token>/calcular", methods=["POST"])
def cliente_calcular_proposta(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente:
        return "Link inválido ou expirado.", 404

    nome_razao = (request.form.get("nome_razao") or "").strip()
    modulo = (request.form.get("modulo") or cliente.get("modulo") or "Investigação Social").strip()
    if modulo not in MODULOS:
        modulo = "Investigação Social"
    sem_campo = eh_servico_sem_campo(modulo)

    if sem_campo:
        cidade = "Atendimento Digital"
        estado = "SP"
        bairro = ""
        prazo_raw = "48 horas"
    else:
        cidade = (request.form.get("cidade") or "").strip()
        estado = normalizar_uf(request.form.get("estado") or "SP")
        bairro = (request.form.get("bairro") or "").strip()
        prazo_raw = (request.form.get("prazo") or "").strip() or PRAZO_PADRAO_CASO

    proposta = calcular_orcamento_oculto(
        nome_razao=nome_razao,
        cidade=cidade,
        bairro=bairro,
        prazo_raw=prazo_raw,
        modulo=modulo,
        uf=estado,
    )
    agora_str = agora_br().strftime("%d/%m/%Y %H:%M")

    with ESTADO_LOCK:
        estado_db = _carregar_estado_locked()
        c_real = estado_db["clientes"].get(cliente["id"])
        if c_real:
            c_real["nome_razao"] = nome_razao
            c_real["modulo"] = modulo
            c_real["proposta"] = proposta
            c_real["definido_pelo_admin"] = False
            c_real["proposta_aceita"] = False
            c_real["ultima_atualizacao"] = agora_str
            pasta_antiga = c_real.get("pasta_nome")
            nova_pasta = slug_pasta_cliente(nome_razao, c_real["id"])
            if pasta_antiga and pasta_antiga != nova_pasta:
                dir_antigo = os.path.join(PASTA_CLIENTES, pasta_antiga)
                dir_novo = os.path.join(PASTA_CLIENTES, nova_pasta)
                os.makedirs(dir_novo, exist_ok=True)
                if os.path.isdir(dir_antigo):
                    for fn in os.listdir(dir_antigo):
                        src = os.path.join(dir_antigo, fn)
                        dst = os.path.join(dir_novo, fn)
                        if os.path.isfile(src) and not os.path.exists(dst):
                            shutil.move(src, dst)
                    shutil.rmtree(dir_antigo, ignore_errors=True)
            c_real["pasta_nome"] = nova_pasta
            _garantir_pasta_cliente(c_real)
            _salvar_estado_locked(estado_db)

    return redirect(url_for("portal_cliente", token=token))


@app.route("/c/<token>/proposta.pdf")
def cliente_baixar_proposta_pdf(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente or not cliente.get("proposta"):
        return "Proposta não encontrada.", 404
    pdf_bytes = gerar_pdf_proposta_bytes(cliente)
    nome_arq = limpar_nome_arquivo("Proposta_AIC", cliente.get("nome_razao") or cliente.get("proposta", {}).get("modulo") or "Cliente", "pdf")
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=nome_arq,
    )


@app.route("/c/<token>/aceitar-proposta", methods=["POST"])
def cliente_aceitar_proposta(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente or not cliente.get("proposta"):
        return redirect(url_for("portal_cliente", token=token))

    agora = agora_br()
    with ESTADO_LOCK:
        estado_db = _carregar_estado_locked()
        c_real = estado_db["clientes"].get(cliente["id"])
        if c_real:
            c_real["proposta_aceita"] = True
            c_real["proposta_aceita_em"] = agora.strftime("%d/%m/%Y %H:%M")
            c_real["proposta_aceita_em_iso"] = agora.isoformat()
            c_real["ultima_atualizacao"] = agora.strftime("%d/%m/%Y %H:%M")
            _salvar_estado_locked(estado_db)

    return redirect(url_for("cliente_formulario", token=token))


@app.route("/c/<token>/formulario", methods=["GET", "POST"])
def cliente_formulario(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente:
        return "Link inválido ou expirado.", 404

    prop = cliente.get("proposta") or {}
    if request.method == "POST":
        razao_social = (request.form.get("razao_social") or "").strip()
        cnpj_cpf = (request.form.get("cnpj_cpf") or "").strip()
        telefone = (request.form.get("telefone") or "").strip()
        email = (request.form.get("email") or "").strip()
        logradouro = (request.form.get("logradouro") or "").strip()
        bairro = (request.form.get("bairro") or "").strip()
        cidade_uf = (request.form.get("cidade_uf") or "").strip()
        cep = (request.form.get("cep") or "").strip()
        investigado_nome = (request.form.get("investigado_nome") or "").strip()
        investigado_telefone = (request.form.get("investigado_telefone") or "").strip()
        investigado_cpf = (request.form.get("investigado_cpf") or "").strip()
        rep_nome = (request.form.get("rep_nome") or "").strip()
        rep_cpf = (request.form.get("rep_cpf") or "").strip()

        dados_contrato = {
            "modulo": prop.get("modulo") or cliente.get("modulo") or "Trabalhista",
            "razao_social": razao_social,
            "cnpj_cpf": cnpj_cpf,
            "telefone": telefone,
            "email": email,
            "logradouro": logradouro,
            "bairro": bairro,
            "cidade_uf": cidade_uf,
            "cep": cep,
            "rep_nome": rep_nome,
            "rep_cpf": rep_cpf,
            "investigado_nome": investigado_nome,
            "investigado_telefone": investigado_telefone,
            "investigado_cpf": investigado_cpf,
            "alvo_bem": investigado_nome,
            "prazo_dias": prop.get("prazo_dias") or PRAZO_PADRAO_CASO,
            "valor_total": formatar_numero_br(prop.get("valor_numerico") or 0.0),
            "foro": "Piracicaba/SP",
        }
        pdf_bytes = gerar_pdf_contrato_bytes(dados_contrato)
        agora = agora_br()

        with ESTADO_LOCK:
            estado_db = _carregar_estado_locked()
            c_real = estado_db["clientes"].get(cliente["id"])
            if c_real:
                pasta_dir = _garantir_pasta_cliente(c_real)
                nome_contrato_arq = limpar_nome_arquivo("Contrato_AIC", razao_social or c_real["id"], "pdf")
                caminho_contrato = os.path.join(pasta_dir, nome_contrato_arq)
                with open(caminho_contrato, "wb") as f:
                    f.write(pdf_bytes)

                c_real["nome_razao"] = razao_social or c_real.get("nome_razao") or ""
                c_real["telefone_cliente"] = telefone or c_real.get("telefone_cliente") or ""
                c_real["contrato_arquivo"] = nome_contrato_arq
                c_real["contrato_gerado"] = True
                c_real["contrato_gerado_em"] = agora.strftime("%d/%m/%Y %H:%M")
                c_real["formulario_dados"] = None
                c_real["ultima_atualizacao"] = agora.strftime("%d/%m/%Y %H:%M")
                _salvar_estado_locked(estado_db)

        return redirect(url_for("cliente_contrato", token=token))

    form_inicial = {
        "razao_social": cliente.get("nome_razao") or prop.get("cliente") or "",
        "cnpj_cpf": "",
        "telefone": cliente.get("telefone_cliente") or "",
        "email": "",
        "logradouro": "",
        "bairro": prop.get("bairro") or "",
        "cidade_uf": f"{prop.get('cidade') or 'Piracicaba'}/{prop.get('uf') or 'SP'}",
        "cep": "",
        "investigado_nome": "",
        "investigado_telefone": "",
        "investigado_cpf": "",
        "rep_nome": "",
        "rep_cpf": "",
    }
    miolo = render_template_string(CLIENTE_FORMULARIO_BODY, token=token, cliente=cliente, form=form_inicial)
    return _render_cliente_page(cliente, miolo)


@app.route("/c/<token>/contrato")
def cliente_contrato(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente:
        return "Link inválido ou expirado.", 404
    miolo = render_template_string(
        CLIENTE_CONTRATO_BODY,
        token=token,
        cliente=cliente,
        proposta=cliente.get("proposta") or {},
    )
    return _render_cliente_page(cliente, miolo)


@app.route("/c/<token>/contrato.pdf")
def cliente_baixar_contrato_pdf(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente:
        return "Contrato não encontrado.", 404
    pasta_dir = _garantir_pasta_cliente(cliente)
    nome_arq = cliente.get("contrato_arquivo")
    if nome_arq:
        caminho = os.path.join(pasta_dir, nome_arq)
        if os.path.isfile(caminho):
            return send_file(caminho, mimetype="application/pdf", as_attachment=True, download_name=nome_arq)

    prop = cliente.get("proposta") or {}
    dados_fallback = {
        "modulo": prop.get("modulo") or cliente.get("modulo") or "Trabalhista",
        "razao_social": cliente.get("nome_razao") or "CONTRATANTE",
        "prazo_dias": prop.get("prazo_dias") or PRAZO_PADRAO_CASO,
        "valor_total": formatar_numero_br(prop.get("valor_numerico") or 0.0),
        "foro": "Piracicaba/SP",
    }
    pdf_bytes = gerar_pdf_contrato_bytes(dados_fallback)
    nome_dl = limpar_nome_arquivo("Contrato_AIC", cliente.get("nome_razao") or "Cliente", "pdf")
    return send_file(io.BytesIO(pdf_bytes), mimetype="application/pdf", as_attachment=True, download_name=nome_dl)


@app.route("/c/<token>/documentos", methods=["GET", "POST"])
def cliente_documentos(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente:
        return "Link inválido ou expirado.", 404

    aviso = None
    if request.method == "POST":
        agora = agora_br()
        enviou_algo = False
        with ESTADO_LOCK:
            estado_db = _carregar_estado_locked()
            c_real = estado_db["clientes"].get(cliente["id"])
            if c_real:
                pasta_dir = _garantir_pasta_cliente(c_real)
                arq_ass = request.files.get("contrato_assinado")
                if arq_ass and arq_ass.filename:
                    ext_a = os.path.splitext(arq_ass.filename)[1].lower() or ".pdf"
                    nome_a = limpar_nome_arquivo("Contrato_Assinado", c_real.get("nome_razao") or c_real["id"], ext_a.lstrip("."))
                    arq_ass.save(os.path.join(pasta_dir, nome_a))
                    c_real["contrato_assinado_arquivo"] = nome_a
                    c_real["contrato_assinado_em"] = agora.strftime("%d/%m/%Y %H:%M")
                    enviou_algo = True

                arq_comp = request.files.get("comprovante_pagamento")
                if arq_comp and arq_comp.filename:
                    ext_c = os.path.splitext(arq_comp.filename)[1].lower() or ".pdf"
                    nome_c = limpar_nome_arquivo("Comprovante_Pagamento", c_real.get("nome_razao") or c_real["id"], ext_c.lstrip("."))
                    arq_comp.save(os.path.join(pasta_dir, nome_c))
                    c_real["comprovante_arquivo"] = nome_c
                    c_real["comprovante_em"] = agora.strftime("%d/%m/%Y %H:%M")
                    enviou_algo = True

                if enviou_algo:
                    c_real["ultima_atualizacao"] = agora.strftime("%d/%m/%Y %H:%M")
                    _salvar_estado_locked(estado_db)
                    aviso = "Documentos enviados com sucesso."
                else:
                    aviso = "Selecione pelo menos um arquivo antes de enviar."
        cliente = obter_cliente_por_token(token) or cliente

    prop = cliente.get("proposta") or {}
    valor_total_num = float(prop.get("valor_numerico") or 0.0)
    valor_sinal_num = float(_arredondar_centavos(_dec(valor_total_num) * Decimal("0.50")))
    pix_copia_cola = gerar_codigo_pix_copia_cola(valor_sinal_num if valor_sinal_num > 0 else 1.0, txid="AIC50")

    miolo = render_template_string(
        CLIENTE_DOCUMENTOS_BODY,
        token=token,
        cliente=cliente,
        aviso=aviso,
        chave_pix=CHAVE_PIX_PAGAMENTO,
        recebedor_pix=RECEBEDOR_PIX_NOME,
        cidade_pix=RECEBEDOR_PIX_CIDADE,
        valor_sinal_fmt=formatar_brl(valor_sinal_num),
        pix_copia_cola=pix_copia_cola,
    )
    return _render_cliente_page(cliente, miolo)


@app.route("/c/<token>/relatorio")
def cliente_relatorio(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente:
        return "Link inválido ou expirado.", 404
    rel = status_relatorio_cliente(cliente, agora_br())
    miolo = render_template_string(CLIENTE_RELATORIO_BODY, token=token, cliente=cliente, rel=rel)
    return _render_cliente_page(cliente, miolo)


@app.route("/c/<token>/relatorio.pdf")
def cliente_baixar_relatorio_pdf(token: str):
    cliente = obter_cliente_por_token(token)
    if not cliente:
        return "Relatório não encontrado.", 404
    rel = status_relatorio_cliente(cliente, agora_br())
    if not rel["relatorio_disponivel"]:
        return "Relatório ainda não liberado para download.", 403
    pasta_dir = _garantir_pasta_cliente(cliente)
    nome_arq = cliente.get("relatorio_arquivo") or ""
    caminho = os.path.join(pasta_dir, nome_arq)
    if not nome_arq or not os.path.isfile(caminho):
        return "Arquivo de relatório não encontrado.", 404
    return send_file(caminho, mimetype="application/pdf", as_attachment=True, download_name=nome_arq)


# ==============================================================================
# ROTAS ADMINISTRATIVAS
# ==============================================================================


@app.route("/admin/login", methods=["GET", "POST"])
def login_admin():
    erro = None
    prox = request.args.get("next") or url_for("admin_clientes")
    if request.method == "POST":
        usuario = (request.form.get("usuario") or "").strip()
        senha = (request.form.get("senha") or "").strip()
        prox = request.form.get("next") or prox
        if usuario == USUARIO_ADMIN and senha == SENHA_ADMIN:
            destino = prox if prox.startswith("/admin") else url_for("admin_clientes")
            resp = make_response(redirect(destino))
            resp.set_cookie(
                NOME_COOKIE_ADMIN,
                _gerar_token_admin(usuario),
                httponly=True,
                samesite="Lax",
                path="/",
            )
            return resp
        erro = "Usuário ou senha inválidos."
    return render_template_string(HTML_LOGIN_ADMIN, erro=erro, next=prox)


@app.route("/admin/logout")
def logout_admin():
    resp = make_response(redirect(url_for("login_admin")))
    resp.delete_cookie(NOME_COOKIE_ADMIN, path="/")
    return resp


@app.route("/admin")
@exigir_admin
def admin_raiz():
    return redirect(url_for("admin_clientes"))


@app.route("/admin/clientes")
@exigir_admin
def admin_clientes():
    estado = carregar_e_limpar_estado()
    clientes_lista = list(estado.get("clientes", {}).values())
    clientes_lista.sort(key=lambda x: x.get("ultima_atualizacao") or "", reverse=True)
    link_gerado = request.args.get("link_gerado") or ""
    aviso = request.args.get("aviso") or ""
    modulo_sel = request.args.get("modulo_sel") or "Levantamento de Dados"
    if modulo_sel not in MODULOS:
        modulo_sel = "Levantamento de Dados"
    link_universal = f"{request.host_url.rstrip('/')}/c/universal?modulo={urllib.parse.quote(modulo_sel)}"

    corpo = render_template_string(
        ADMIN_CLIENTES_BODY,
        clientes=clientes_lista,
        link_gerado=link_gerado,
        link_universal=link_universal,
        modulo_selecionado=modulo_sel,
        modulos=MODULOS,
        aviso=aviso,
    )
    return _render_admin_page("clientes", corpo)


@app.route("/admin/lista-clientes")
@exigir_admin
def admin_lista_clientes():
    estado = carregar_e_limpar_estado()
    clientes_resumo = []
    for cid, c in estado.get("clientes", {}).items():
        prop = c.get("proposta") or {}
        nome_exib = (c.get("nome_razao") or prop.get("cliente") or "").strip() or f"Cliente {c.get('pasta_nome') or cid[:6]}"
        tel_exib = (c.get("telefone_cliente") or "").strip()
        cidade_exib = (prop.get("cidade") or "").strip() or "Não informada"
        valor_exib = (prop.get("investimento") or "").strip() or "Não definida"
        modulo_exib = (prop.get("modulo") or c.get("modulo") or c.get("modulo_pre_selecionado") or "Não informado").strip()
        clientes_resumo.append({
            "id": cid,
            "nome": nome_exib,
            "telefone": tel_exib,
            "cidade": cidade_exib,
            "valor_proposta": valor_exib,
            "modulo": modulo_exib,
            "ultima_atualizacao": c.get("ultima_atualizacao") or "",
        })
    clientes_resumo.sort(key=lambda x: x["ultima_atualizacao"], reverse=True)
    corpo = render_template_string(ADMIN_LISTA_CLIENTES_BODY, clientes=clientes_resumo)
    return _render_admin_page("lista_clientes", corpo)


@app.route("/admin/lista-clientes/<cliente_id>")
@exigir_admin
def admin_detalhe_cliente(cliente_id: str):
    estado = carregar_e_limpar_estado()
    c = estado.get("clientes", {}).get(cliente_id)
    if not c:
        return redirect(url_for("admin_lista_clientes"))
    prop = c.get("proposta") or {}
    nome_exib = (c.get("nome_razao") or prop.get("cliente") or "").strip() or f"Cliente {c.get('pasta_nome') or cliente_id[:6]}"
    tel_exib = (c.get("telefone_cliente") or "").strip()
    cidade_exib = (prop.get("cidade") or "").strip() or "Não informada"
    valor_exib = (prop.get("investimento") or "").strip() or "Não definida"
    detalhe = {
        "id": cliente_id,
        "nome": nome_exib,
        "telefone": tel_exib,
        "wa_url": _montar_url_wa_me_cliente(tel_exib),
        "cidade": cidade_exib,
        "valor_proposta": valor_exib,
    }
    corpo = render_template_string(ADMIN_DETALHE_CLIENTE_BODY, detalhe=detalhe)
    return _render_admin_page("lista_clientes", corpo)


@app.route("/admin/gerar-link-cliente", methods=["POST"])
@exigir_admin
def admin_gerar_link_cliente():
    modulo_inicial = (request.form.get("modulo_inicial") or "Levantamento de Dados").strip()
    if modulo_inicial not in MODULOS:
        modulo_inicial = "Levantamento de Dados"
    tipo_link = (request.form.get("tipo_link") or "padrao").strip().lower()
    base_url = request.host_url.rstrip("/")

    if tipo_link == "universal":
        link_univ = f"{base_url}/c/universal?modulo={urllib.parse.quote(modulo_inicial)}"
        return redirect(
            url_for(
                "admin_clientes",
                link_gerado=link_univ,
                modulo_sel=modulo_inicial,
                aviso=f"Link universal pronto para o módulo '{modulo_inicial}'. Qualquer cliente pode usá-lo.",
            )
        )

    novo_reg = criar_novo_link_cliente(modulo_inicial=modulo_inicial, origem_universal=False)
    link_cli = f"{base_url}/c/{novo_reg['token']}"
    return redirect(
        url_for(
            "admin_clientes",
            link_gerado=link_cli,
            modulo_sel=modulo_inicial,
            aviso=f"Link padrão criado para o módulo '{modulo_inicial}' — Pasta: {novo_reg['pasta_nome']}.",
        )
    )


@app.route("/admin/cliente/<cliente_id>/relatorio", methods=["GET", "POST"])
@exigir_admin
def admin_inserir_relatorio(cliente_id: str):
    estado = carregar_e_limpar_estado()
    cliente = estado.get("clientes", {}).get(cliente_id)
    if not cliente:
        return "Cliente não encontrado.", 404

    aviso = None
    if request.method == "POST":
        arq = request.files.get("arquivo_relatorio")
        if arq and arq.filename:
            agora = agora_br()
            exp_dt = agora + timedelta(days=7)
            with ESTADO_LOCK:
                estado_db = _carregar_estado_locked()
                c_real = estado_db["clientes"].get(cliente_id)
                if c_real:
                    pasta_dir = _garantir_pasta_cliente(c_real)
                    nome_rel = limpar_nome_arquivo("Relatorio_AIC", c_real.get("nome_razao") or cliente_id, "pdf")
                    arq.save(os.path.join(pasta_dir, nome_rel))
                    c_real["relatorio_arquivo"] = nome_rel
                    c_real["relatorio_postado_em"] = agora.strftime("%d/%m/%Y %H:%M")
                    c_real["relatorio_postado_iso"] = agora.isoformat()
                    c_real["expira_em"] = exp_dt.strftime("%d/%m/%Y %H:%M")
                    c_real["expira_em_iso"] = exp_dt.isoformat()
                    c_real["ultima_atualizacao"] = agora.strftime("%d/%m/%Y %H:%M")
                    _salvar_estado_locked(estado_db)
            return redirect(url_for("admin_clientes", aviso=f"Relatório postado. Tudo será excluído em {exp_dt.strftime('%d/%m/%Y %H:%M')}."))
        aviso = "Selecione um arquivo PDF de relatório."

    corpo = render_template_string(ADMIN_INSERIR_RELATORIO_BODY, cliente=cliente, aviso=aviso)
    return _render_admin_page("clientes", corpo)


@app.route("/admin/cliente/<cliente_id>/contrato-assinado")
@exigir_admin
def admin_baixar_contrato_assinado(cliente_id: str):
    estado = carregar_e_limpar_estado()
    cliente = estado.get("clientes", {}).get(cliente_id)
    if not cliente or not cliente.get("contrato_assinado_arquivo"):
        return "Contrato assinado não encontrado.", 404
    caminho = os.path.join(_garantir_pasta_cliente(cliente), cliente["contrato_assinado_arquivo"])
    if not os.path.isfile(caminho):
        return "Arquivo não encontrado no disco.", 404
    return send_file(caminho, as_attachment=True, download_name=cliente["contrato_assinado_arquivo"])


@app.route("/admin/cliente/<cliente_id>/comprovante")
@exigir_admin
def admin_baixar_comprovante(cliente_id: str):
    estado = carregar_e_limpar_estado()
    cliente = estado.get("clientes", {}).get(cliente_id)
    if not cliente or not cliente.get("comprovante_arquivo"):
        return "Comprovante não encontrado.", 404
    caminho = os.path.join(_garantir_pasta_cliente(cliente), cliente["comprovante_arquivo"])
    if not os.path.isfile(caminho):
        return "Arquivo não encontrado no disco.", 404
    return send_file(caminho, as_attachment=True, download_name=cliente["comprovante_arquivo"])


@app.route("/admin/cliente/<cliente_id>/excluir", methods=["POST"])
@exigir_admin
def admin_excluir_cliente(cliente_id: str):
    with ESTADO_LOCK:
        estado_db = _carregar_estado_locked()
        removido = estado_db.get("clientes", {}).pop(cliente_id, None)
        if removido and removido.get("pasta_nome"):
            pasta_dir = os.path.join(PASTA_CLIENTES, removido["pasta_nome"])
            if os.path.isdir(pasta_dir):
                shutil.rmtree(pasta_dir, ignore_errors=True)
        _salvar_estado_locked(estado_db)
    return redirect(url_for("admin_clientes", aviso="Pasta e registros do cliente excluídos."))


@app.route("/admin/calculadora", methods=["GET", "POST"])
@exigir_admin
def admin_calculadora():
    estado = carregar_e_limpar_estado()
    clientes_lista = list(estado.get("clientes", {}).values())
    cliente_id_sel = (request.values.get("cliente_id") or "").strip()
    cliente_sel = estado.get("clientes", {}).get(cliente_id_sel) if cliente_id_sel else None

    prop_base = (cliente_sel or {}).get("proposta") or {}
    form_calc = {
        "modulo": prop_base.get("modulo") or (cliente_sel or {}).get("modulo") or "Investigação Social",
        "cidade": prop_base.get("cidade") or "Piracicaba",
        "uf": prop_base.get("uf") or "SP",
        "bairro": prop_base.get("bairro") or "",
        "prazo": prop_base.get("prazo_dias") or PRAZO_PADRAO_CASO,
        "dias_campo": int(prop_base.get("dias_campo") or 7),
        "modo_arredondamento": "dezena",
    }
    aviso = None

    if request.method == "POST":
        acao = (request.form.get("acao") or "calcular").strip()
        cliente_id_sel = (request.form.get("cliente_id") or "").strip()
        cliente_sel = estado.get("clientes", {}).get(cliente_id_sel) if cliente_id_sel else None
        form_calc["modulo"] = (request.form.get("modulo") or "Investigação Social").strip()
        if form_calc["modulo"] not in MODULOS:
            form_calc["modulo"] = "Investigação Social"
        form_calc["cidade"] = (request.form.get("cidade") or "Piracicaba").strip()
        form_calc["uf"] = normalizar_uf(request.form.get("uf") or "SP")
        form_calc["bairro"] = (request.form.get("bairro") or "").strip()
        form_calc["prazo"] = formatar_prazo_dias(request.form.get("prazo") or PRAZO_PADRAO_CASO)
        try:
            form_calc["dias_campo"] = max(1, int(request.form.get("dias_campo") or 7))
        except ValueError:
            form_calc["dias_campo"] = 7
        form_calc["modo_arredondamento"] = (request.form.get("modo_arredondamento") or "dezena").strip().lower()

        if acao == "aplicar_cliente" and cliente_sel:
            nome_cli = cliente_sel.get("nome_razao") or (cliente_sel.get("proposta") or {}).get("cliente") or "Cliente"
            nova_prop = calcular_orcamento_oculto(
                nome_razao=nome_cli,
                cidade=form_calc["cidade"],
                bairro=form_calc["bairro"],
                prazo_raw=form_calc["prazo"],
                modulo=form_calc["modulo"],
                uf=form_calc["uf"],
                dias_campo=form_calc["dias_campo"],
            )
            agora_str = agora_br().strftime("%d/%m/%Y %H:%M")
            with ESTADO_LOCK:
                estado_db = _carregar_estado_locked()
                c_real = estado_db["clientes"].get(cliente_id_sel)
                if c_real:
                    c_real["modulo"] = form_calc["modulo"]
                    c_real["proposta"] = nova_prop
                    c_real["definido_pelo_admin"] = True
                    c_real["ultima_atualizacao"] = agora_str
                    _salvar_estado_locked(estado_db)
            aviso = f"Proposta atualizada para {nome_cli}: {nova_prop['investimento']} ({nova_prop['prazo_dias']})."

    det = calcular_detalhado_admin(
        cidade=form_calc["cidade"],
        uf=form_calc["uf"],
        bairro=form_calc["bairro"],
        prazo_raw=form_calc["prazo"],
        modulo=form_calc["modulo"],
        dias_campo=form_calc["dias_campo"],
        modo_arredondamento=form_calc["modo_arredondamento"],
    )
    corpo = render_template_string(
        ADMIN_CALCULADORA_BODY,
        aviso=aviso,
        clientes_lista=clientes_lista,
        cliente_id_sel=cliente_id_sel,
        modulos=MODULOS,
        form_calc=form_calc,
        det=det,
        formatar_brl=formatar_brl,
    )
    return _render_admin_page("calculadora", corpo)


@app.route("/admin/prospeccao", methods=["GET", "POST"])
@exigir_admin
def admin_prospeccao():
    mensagem_padrao = (
        "Olá! Tudo bem? Sou da A.I.C - Agência de Investigação Charlie "
        "(https://wa.me/5519990256320). Apresentamos nossos serviços de investigação "
        "particular (trabalhista, familiar, empresarial, localização e diligências em campo) "
        "com sigilo e conformidade legal."
    )
    form_prosp = {
        "ramo": "",
        "cidade": "Piracicaba",
        "uf": "SP",
        "mensagem": mensagem_padrao,
    }
    resultados: list[dict] = []
    aviso = None

    if request.method == "POST":
        acao = (request.form.get("acao") or "pesquisar").strip().lower()
        ramo = (request.form.get("ramo") or "").strip()
        cidade = (request.form.get("cidade") or "").strip()
        uf = normalizar_uf(request.form.get("uf") or "SP")
        mensagem = (request.form.get("mensagem") or mensagem_padrao).strip() or mensagem_padrao

        form_prosp["ramo"] = ramo
        form_prosp["cidade"] = cidade
        form_prosp["uf"] = uf
        form_prosp["mensagem"] = mensagem

        if acao == "limpar_resultados":
            resultados = []
            aviso = "Pesquisa encontrada limpa."
        elif ramo and cidade:
            encontrados, fontes, diag = buscar_empresas_whatsapp(ramo, cidade, uf)
            for item in encontrados:
                item_copia = dict(item)
                item_copia["wpp_url"] = _montar_url_whatsapp_saida(item_copia["whatsapp_full"], mensagem)
                resultados.append(item_copia)
            if resultados:
                fontes_str = ", ".join(fontes) if fontes else "fontes integradas"
                aviso = f"{len(resultados)} contato(s) encontrado(s) em {cidade} - {uf} ({fontes_str})."
            else:
                diag_txt = f" ({' | '.join(diag[:3])})" if diag else ""
                aviso = f"Nenhum contato encontrado para '{ramo}' em {cidade} - {uf}{diag_txt}."
        else:
            aviso = "Informe o que deseja pesquisar e a cidade."

    corpo = render_template_string(
        ADMIN_PROSPECCAO_BODY,
        form_prosp=form_prosp,
        resultados=resultados,
        aviso=aviso,
    )
    return _render_admin_page("prospeccao", corpo)


@app.route("/admin/contatos-sp", methods=["GET", "POST"])
@exigir_admin
def admin_contatos_sp():
    aviso = None
    filtro_cidade = (request.values.get("cidade") or "").strip()
    filtro_criterio = (request.values.get("criterio") or "").strip()
    filtro_status = (request.values.get("status") or "").strip()

    if request.method == "POST":
        acao = (request.form.get("acao") or "").strip()
        if acao == "adicionar":
            ok, msg = adicionar_contato_sp(
                nome=request.form.get("nome") or "",
                criterio=request.form.get("criterio") or "advocacia_familia",
                cidade=request.form.get("cidade") or "Piracicaba",
                telefone=request.form.get("telefone") or "",
                email=request.form.get("email") or "",
                observacao=request.form.get("observacao") or "",
                status="Novo",
            )
            aviso = msg if ok else f"Atenção: {msg}"
        elif acao == "importar_web":
            cid_imp = (request.form.get("cidade_import") or "Piracicaba").strip()
            crit_imp = (request.form.get("criterio_import") or "advocacia_familia").strip()
            _, msg = importar_contatos_sp_da_web(cid_imp, crit_imp)
            aviso = msg
            filtro_cidade = cid_imp
            filtro_criterio = crit_imp
        elif acao == "atualizar_status":
            cid_item = (request.form.get("contato_id") or "").strip()
            novo_st = (request.form.get("novo_status") or "Novo").strip()
            if novo_st in ("Novo", "Contatado", "Em Negociação", "Convertido"):
                base = carregar_contatos_sp()
                for item in base:
                    if item.get("id") == cid_item:
                        item["status"] = novo_st
                        break
                salvar_contatos_sp(base)
                aviso = f"Status atualizado para '{novo_st}'."
        elif acao == "excluir":
            cid_item = (request.form.get("contato_id") or "").strip()
            base = [item for item in carregar_contatos_sp() if item.get("id") != cid_item]
            salvar_contatos_sp(base)
            aviso = "Contato removido da base de São Paulo."

    base_sp = carregar_contatos_sp()
    filtrados: list[dict] = []
    cidade_f_norm = normalizar_texto(filtro_cidade)

    for item in base_sp:
        if not _eh_contato_sp_valido(item.get("cidade") or "", item.get("uf") or "SP", item.get("telefone") or ""):
            continue
        if filtro_criterio and item.get("criterio") != filtro_criterio:
            continue
        if filtro_status and item.get("status") != filtro_status:
            continue
        if cidade_f_norm:
            c_item_norm = normalizar_texto(item.get("cidade") or "")
            ddd_item = (item.get("whatsapp_full") or "")[4:6]
            if cidade_f_norm not in c_item_norm and cidade_f_norm != ddd_item:
                continue

        crit_info = CRITERIOS_SP_INVESTIGACAO.get(
            item.get("criterio") or "advocacia_familia",
            CRITERIOS_SP_INVESTIGACAO["advocacia_familia"],
        )
        msg_wpp = (
            f"Olá! Tudo bem? Sou da A.I.C - Agência de Investigação Charlie "
            f"({WHATSAPP_AIC_URL}). Atuamos em {item.get('cidade') or 'SP'} com investigação "
            f"particular ({crit_info['label']}), com sigilo e conformidade legal."
        )
        item_view = dict(item)
        item_view["criterio_label"] = crit_info["label"]
        item_view["prioridade"] = crit_info["prioridade"]
        item_view["wpp_url"] = _montar_url_whatsapp_saida(item["whatsapp_full"], msg_wpp)
        filtrados.append(item_view)

    corpo = render_template_string(
        ADMIN_CONTATOS_SP_BODY,
        aviso=aviso,
        criterios=CRITERIOS_SP_INVESTIGACAO,
        contatos=filtrados,
        filtro_cidade=filtro_cidade,
        filtro_criterio=filtro_criterio,
        filtro_status=filtro_status,
    )
    return _render_admin_page("contatos_sp", corpo)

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


ADMIN_CONTATOS_BODY = """
{% if aviso %}
  <div class="aviso">{{ aviso }}</div>
{% endif %}

<div class="card">
  <h3>Novo Contato</h3>
  <form method="post" action="/admin/contatos/novo">
    <div class="grid-3">
      <div>
        <label for="nc_nome">Nome / Empresa / Escritório *</label>
        <input id="nc_nome" type="text" name="nome" required placeholder="Ex.: Silva & Associados Advocacia" />
      </div>
      <div>
        <label for="nc_seg">Segmento</label>
        <input id="nc_seg" type="text" name="segmento" list="lista_segmentos_dir" value="1. Escritórios de Advocacia" placeholder="Ex.: 1. Escritórios de Advocacia" />
        <datalist id="lista_segmentos_dir">
          {% for seg in segmentos %}
            <option value="{{ seg }}"></option>
          {% endfor %}
        </datalist>
      </div>
      <div>
        <label for="nc_cid">Cidade</label>
        <input id="nc_cid" type="text" name="cidade" value="Piracicaba - SP" placeholder="Ex.: Piracicaba - SP" />
      </div>
    </div>

    <div class="grid-3" style="margin-top:12px;">
      <div>
        <label for="nc_end">Endereço</label>
        <input id="nc_end" type="text" name="endereco" placeholder="Rua, número, bairro..." />
      </div>
      <div>
        <label for="nc_tel">Telefone</label>
        <input id="nc_tel" type="text" name="telefone" placeholder="Ex.: (19) 3433-0000" />
      </div>
      <div>
        <label for="nc_wpp">WhatsApp (com DDD)</label>
        <input id="nc_wpp" type="text" name="whatsapp" placeholder="Ex.: (19) 99999-9999" />
      </div>
    </div>

    <div style="margin-top:12px;">
      <label for="nc_canal">Canal / Site / Observação</label>
      <input id="nc_canal" type="text" name="canal" placeholder="Ex.: site.com.br ou Google Maps" />
    </div>

    <div style="margin-top:12px;">
      <button type="submit" class="btn-ok">Salvar Novo Contato</button>
    </div>
  </form>
</div>

<div class="card">
  <h3>Contatos — Diretório Consolidado ({{ total_geral }} registros)</h3>
  <form method="get" action="/admin/contatos">
    <div class="grid-2">
      <div>
        <label for="f_seg">Filtrar por Segmento</label>
        <select id="f_seg" name="segmento">
          <option value="">Todos os segmentos</option>
          {% for seg in segmentos %}
            <option value="{{ seg }}" {{ 'selected' if filtro_segmento == seg else '' }}>{{ seg }}</option>
          {% endfor %}
        </select>
      </div>
      <div>
        <label for="f_busca">Buscar por nome, cidade, endereço ou telefone</label>
        <input id="f_busca" type="text" name="busca" value="{{ filtro_busca }}" placeholder="Digite para filtrar..." />
      </div>
    </div>
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;">
      <button type="submit" class="btn-prim">Filtrar</button>
      <a class="btn-sec" href="/admin/contatos">Limpar</a>
    </div>
  </form>
</div>

<div class="card">
  <h3>Registros ({{ contatos | length }})</h3>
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
        {% if item.wpp_url %}
          <div class="acoes">
            <a class="btn-wpp-envio" href="{{ item.wpp_url }}" target="_blank" rel="noopener noreferrer">
              WhatsApp ({{ item.whatsapp_fmt }})
            </a>
          </div>
        {% endif %}
      </div>
    {% endfor %}
  {% else %}
    <p style="margin:0;font-size:13px;color:#94a3b8;">Nenhum contato encontrado.</p>
  {% endif %}
</div>
"""


@app.route("/admin/contatos/novo", methods=["POST"])
@exigir_admin
def admin_contatos_novo():
    nome = (request.form.get("nome") or "").strip()
    segmento = (request.form.get("segmento") or "Outros").strip()
    cidade = (request.form.get("cidade") or "Piracicaba - SP").strip()
    endereco = (request.form.get("endereco") or "Não informado").strip()
    telefone = (request.form.get("telefone") or "").strip()
    whatsapp_raw = (request.form.get("whatsapp") or "").strip()
    canal = (request.form.get("canal") or "Cadastro Manual").strip()

    if not nome:
        return redirect(url_for("admin_contatos", aviso="Informe o nome do contato."))

    norm = _normalizar_whatsapp_br(whatsapp_raw)
    if not norm and telefone:
        norm = _normalizar_whatsapp_br(telefone)

    telefone_exibicao = telefone or (norm[1] if norm else "Não informado")
    wpp_status = f"Sim — {norm[1]}" if norm else (whatsapp_raw or "Não informado")

    base = carregar_diretorio_contatos()
    novo_id = f"dir_{len(base) + 1:03d}_{secrets.token_hex(2)}"
    base.insert(0, {
        "id": novo_id,
        "segmento": segmento or "Outros",
        "nome": nome,
        "cidade": cidade or "Piracicaba - SP",
        "endereco": endereco or "Não informado",
        "telefone": telefone_exibicao,
        "whatsapp_status": wpp_status,
        "whatsapp_full": norm[0] if norm else "",
        "whatsapp_fmt": norm[1] if norm else "",
        "tem_whatsapp": bool(norm),
        "canal": canal or "Cadastro Manual",
    })
    salvar_diretorio_contatos(base)
    return redirect(url_for("admin_contatos", aviso="Contato salvo com sucesso."))


@app.route("/admin/contatos")
@exigir_admin
def admin_contatos():
    aviso = request.args.get("aviso") or ""
    filtro_segmento = (request.args.get("segmento") or "").strip()
    filtro_busca = (request.args.get("busca") or "").strip()

    base = carregar_diretorio_contatos()
    segmentos = list(dict.fromkeys(i.get("segmento") or "" for i in base if i.get("segmento")))
    busca_norm = normalizar_texto(filtro_busca)

    msg_padrao = (
        f"Olá! Tudo bem? Sou da A.I.C - Agência de Investigação Charlie ({WHATSAPP_AIC_URL}). "
        "Atuamos com investigação particular e inteligência empresarial em Piracicaba e região."
    )

    filtrados: list[dict] = []
    for item in base:
        if filtro_segmento and item.get("segmento") != filtro_segmento:
            continue
        if busca_norm:
            alvo = normalizar_texto(
                f"{item.get('nome', '')} {item.get('cidade', '')} {item.get('endereco', '')} "
                f"{item.get('telefone', '')} {item.get('canal', '')}"
            )
            if busca_norm not in alvo:
                continue

        view_item = dict(item)
        tem_wpp = bool(item.get("tem_whatsapp") and item.get("whatsapp_full"))
        view_item["wpp_url"] = (
            _montar_url_whatsapp_saida(item["whatsapp_full"], msg_padrao)
            if tem_wpp
            else ""
        )
        filtrados.append(view_item)

    corpo = render_template_string(
        ADMIN_CONTATOS_BODY,
        aviso=aviso,
        total_geral=len(base),
        segmentos=segmentos,
        contatos=filtrados,
        filtro_segmento=filtro_segmento,
        filtro_busca=filtro_busca,
    )
    return _render_admin_page("contatos", corpo)



@app.route("/admin/contratos")
@exigir_admin
def admin_contratos():
    estado = carregar_e_limpar_estado()
    cliente_id = request.args.get("cliente_id") or ""
    cliente = estado.get("clientes", {}).get(cliente_id) if cliente_id else None
    prop = (cliente or {}).get("proposta") or {}
    dados_form = {
        "modulo": prop.get("modulo") or (cliente or {}).get("modulo") or "Trabalhista",
        "razao_social": (cliente or {}).get("nome_razao") or prop.get("cliente") or "",
        "cnpj_cpf": "",
        "inscricao_estadual": "",
        "logradouro": "",
        "bairro": prop.get("bairro") or "",
        "cidade_uf": f"{prop.get('cidade') or 'Piracicaba'}/{prop.get('uf') or 'SP'}",
        "cep": "",
        "telefone": (cliente or {}).get("telefone_cliente") or "",
        "email": "",
        "rep_nome": "",
        "rep_cargo": "",
        "rep_nacionalidade": "brasileiro(a)",
        "rep_estado_civil": "",
        "rep_profissao": "",
        "rep_cpf": "",
        "rep_rg": "",
        "investigado_nome": "",
        "investigado_telefone": "",
        "investigado_cpf": "",
        "alvo_bem": "",
        "valor_total": formatar_numero_br(prop.get("valor_numerico") or 0.0) if prop else "",
        "diarias_ativas": "7 diárias alternadas",
        "prazo_dias": prop.get("prazo_dias") or PRAZO_PADRAO_CASO,
        "carga_diaria": "até 8 horas por turno",
        "foro": "Piracicaba/SP",
        "observacoes_contrato": "",
    }
    corpo = render_template_string(ADMIN_CONTRATOS_BODY, modulos=MODULOS, dados_form=dados_form, cliente_id=cliente_id)
    return _render_admin_page("contratos", corpo)


@app.route("/admin/gerar-contrato", methods=["POST"])
@exigir_admin
def admin_gerar_contrato():
    cliente_id = (request.form.get("cliente_id") or "").strip()
    dados = {
        "modulo": (request.form.get("modulo") or "Trabalhista").strip(),
        "razao_social": (request.form.get("razao_social") or "").strip(),
        "cnpj_cpf": (request.form.get("cnpj_cpf") or "").strip(),
        "inscricao_estadual": (request.form.get("inscricao_estadual") or "").strip(),
        "logradouro": (request.form.get("logradouro") or "").strip(),
        "bairro": (request.form.get("bairro") or "").strip(),
        "cidade_uf": (request.form.get("cidade_uf") or "Piracicaba/SP").strip(),
        "cep": (request.form.get("cep") or "").strip(),
        "telefone": (request.form.get("telefone") or "").strip(),
        "email": (request.form.get("email") or "").strip(),
        "rep_nome": (request.form.get("rep_nome") or "").strip(),
        "rep_cargo": (request.form.get("rep_cargo") or "").strip(),
        "rep_nacionalidade": (request.form.get("rep_nacionalidade") or "brasileiro(a)").strip(),
        "rep_estado_civil": (request.form.get("rep_estado_civil") or "").strip(),
        "rep_profissao": (request.form.get("rep_profissao") or "").strip(),
        "rep_cpf": (request.form.get("rep_cpf") or "").strip(),
        "rep_rg": (request.form.get("rep_rg") or "").strip(),
        "investigado_nome": (request.form.get("investigado_nome") or "").strip(),
        "investigado_telefone": (request.form.get("investigado_telefone") or "").strip(),
        "investigado_cpf": (request.form.get("investigado_cpf") or "").strip(),
        "alvo_bem": (request.form.get("alvo_bem") or "").strip(),
        "valor_total": (request.form.get("valor_total") or "").strip(),
        "diarias_ativas": (request.form.get("diarias_ativas") or "7 diárias alternadas").strip(),
        "prazo_dias": (request.form.get("prazo_dias") or PRAZO_PADRAO_CASO).strip(),
        "carga_diaria": (request.form.get("carga_diaria") or "até 8 horas por turno").strip(),
        "foro": (request.form.get("foro") or "Piracicaba/SP").strip(),
        "observacoes": (request.form.get("observacoes_contrato") or "").strip(),
    }
    pdf_bytes = gerar_pdf_contrato_bytes(dados)
    if cliente_id:
        agora = agora_br()
        with ESTADO_LOCK:
            estado_db = _carregar_estado_locked()
            c_real = estado_db["clientes"].get(cliente_id)
            if c_real:
                pasta_dir = _garantir_pasta_cliente(c_real)
                nome_arq = limpar_nome_arquivo("Contrato_AIC", dados["razao_social"] or cliente_id, "pdf")
                with open(os.path.join(pasta_dir, nome_arq), "wb") as f:
                    f.write(pdf_bytes)
                c_real["contrato_arquivo"] = nome_arq
                c_real["contrato_gerado"] = True
                c_real["contrato_gerado_em"] = agora.strftime("%d/%m/%Y %H:%M")
                c_real["ultima_atualizacao"] = agora.strftime("%d/%m/%Y %H:%M")
                _salvar_estado_locked(estado_db)
    nome_dl = limpar_nome_arquivo("Contrato_AIC", dados["razao_social"] or "Cliente", "pdf")
    return send_file(io.BytesIO(pdf_bytes), mimetype="application/pdf", as_attachment=True, download_name=nome_dl)


@app.route("/admin/relatorios")
@exigir_admin
def admin_relatorios():
    modulo_atual = request.args.get("modulo") or "Trabalhista"
    if modulo_atual not in MODULOS:
        modulo_atual = "Trabalhista"
    corpo = render_template_string(
        ADMIN_RELATORIOS_BODY,
        modulos=MODULOS,
        modulo_atual=modulo_atual,
        texto_padrao=TEXTO_PADRAO_RELATO,
    )
    return _render_admin_page("relatorios", corpo)


@app.route("/admin/gerar-relatorio", methods=["POST"])
@exigir_admin
def admin_gerar_relatorio():
    agora = agora_br()
    modulo = (request.form.get("modulo") or "Trabalhista").strip()
    if modulo not in MODULOS:
        modulo = "Trabalhista"
    contratante = (request.form.get("contratante") or "CONTRATANTE").strip()
    doc_contratante = (request.form.get("doc_contratante") or "Não informado").strip()
    rep_legal = (request.form.get("rep_legal") or "Não se aplica").strip()
    alvo_objeto = (request.form.get("alvo_objeto") or "Não informado").strip()
    periodo = (request.form.get("periodo_diligencias") or agora.strftime("%d/%m/%Y")).strip()
    relato = (request.form.get("relato") or TEXTO_PADRAO_RELATO).strip()
    protocolo_custom = (request.form.get("protocolo_custom") or "").strip()

    cod_mod = CODIGOS_MODULO.get(modulo, "GEN")
    protocolo = protocolo_custom or f"AIC-{agora.strftime('%Y%m%d')}-{cod_mod}-{secrets.token_hex(2).upper()}"
    fotos_preparadas, _ = extrair_fotos_do_request(request.files, request.form)

    dados_rel = {
        "protocolo": protocolo,
        "modulo": modulo,
        "contratante": contratante,
        "doc_contratante": doc_contratante,
        "rep_legal": rep_legal,
        "alvo_objeto": alvo_objeto,
        "periodo": periodo,
        "relato": relato,
        "agora": agora,
    }

    pdf_pass1 = renderizar_pdf_relatorio(dados_rel, fotos_preparadas, total_paginas_final=None)
    total_pags = max(2, pdf_pass1.count(b"/Type /Page") - pdf_pass1.count(b"/Type /Pages"))
    pdf_final = renderizar_pdf_relatorio(dados_rel, fotos_preparadas, total_paginas_final=total_pags)

    nome_dl = limpar_nome_arquivo("Relatorio_AIC", protocolo, "pdf")
    return send_file(io.BytesIO(pdf_final), mimetype="application/pdf", as_attachment=True, download_name=nome_dl)


if __name__ == "__main__":
    os.makedirs(PASTA_DADOS, exist_ok=True)
    os.makedirs(PASTA_CLIENTES, exist_ok=True)
    carregar_e_limpar_estado()
    carregar_contatos_sp()
    porta = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=porta, debug=False)
