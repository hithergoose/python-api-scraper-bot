import os
import json
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import pandas as pd
import gspread
from gspread_dataframe import set_with_dataframe
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# Constantes del proyecto
PROYECTOS_PERMITIDOS = [
    "CIUDAD MADERAS BOSQUES", "CIUDAD MADERAS CELAYA", "CIUDAD MADERAS CORREGIDORA QUERÉTARO", "CIUDAD MADERAS LEON",
    "CIUDAD MADERAS MONTAÑA LEÓN", "CIUDAD MADERAS MONTAÑA QUERÉTARO", "CIUDAD MADERAS MONTAÑA SAN LUIS", "CIUDAD MADERAS NORTE QUERETARO",
    "CIUDAD MADERAS PENÍNSULA", "CIUDAD MADERAS PRIVADA BOSQUES", "CIUDAD MADERAS PRIVADA CORREGIDORA", "CIUDAD MADERAS PRIVADA PENÍNSULA",
    "CIUDAD MADERAS QUERÉTARO", "CIUDAD MADERAS SAN LUIS POTOSI", "CIUDAD MADERAS SAN MIGUEL", "CIUDAD MADERAS SUR I", "CIUDAD MADERAS SUR II"
]
HOJA_DESTINO = "Contactos"
ID_HOJA_CALCULO = "18A475JufsfP1UXuIF2Etf-6uttW538vyuKYj7aWgaWM" # Tu Excel de Contactos
ID_CARPETA_DRIVE = "0ACgWjO0lUP4yUk9PVA" # Revisa si quieres usar esta misma carpeta de respaldos

def enviar_correo(asunto, cuerpo_html, destinatarios):
    remitente = "aux.adm6@gph.mx"
    password = os.environ.get("EMAIL_PASSWORD")
    
    msg = MIMEMultipart("alternative")
    msg['Subject'] = asunto
    msg['From'] = remitente
    msg['To'] = ", ".join(destinatarios)
    msg.attach(MIMEText(cuerpo_html, "html"))
    
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(remitente, password)
            server.sendmail(remitente, destinatarios, msg.as_string())
        print("✅ Correo enviado con éxito.")
    except Exception as e:
        print(f"❌ Error al enviar el correo: {e}")

def fetch_contactos(session, url, payload, headers):
    """Función auxiliar para hacer peticiones en paralelo"""
    try:
        resp = session.post(url, json=payload, headers=headers, timeout=30)
        parsed = resp.json()
        
        if isinstance(parsed, list): return parsed
        if parsed and "data" in parsed and isinstance(parsed["data"], list): return parsed["data"]
        if parsed and "contactos" in parsed and isinstance(parsed["contactos"], list): return parsed["contactos"]
        return []
    except Exception as e:
        print(f"⚠️ Error extrayendo {payload.get('id_proy')}: {e}")
        return []

def ejecutar_bot():
    print("🚀 INICIANDO BOT EXTRACTOR DE CONTACTOS...")
    inicio = datetime.now()
    
    session = requests.Session()
    retry = Retry(total=5, backoff_factor=2, status_forcelist=[500, 502, 503, 504])
    adapter = HTTPAdapter(max_retries=retry)
    session.mount('http://', adapter)
    session.mount('https://', adapter)

    try:
        # ==========================================
        # FASE 1: INICIO DE SESIÓN
        # ==========================================
        print("🔑 Autenticando en la API...")
        url_login = "https://api-cobranza.gphsis.com/index.php/User/verificar_gmail"
        payload_login = json.loads(os.environ.get("API_LOGIN_PAYLOAD"))
        
        resp_login = session.post(url_login, json=payload_login, timeout=10)
        if resp_login.status_code == 200 and resp_login.json().get("status") == 1:
            mi_token = resp_login.json()["data"]["token"]
            print("✅ Login Exitoso.")
        else:
            raise Exception("Fallo en el login de la API.")

        headers_api = {"authorization": mi_token, "Content-Type": "application/json"}

        # ==========================================
        # FASE 2: OBTENER PROYECTOS PERMITIDOS
        # ==========================================
        print("📋 Descargando catálogo de proyectos...")
        resp_proyectos = session.get("https://api-cobranza.gphsis.com/index.php/Catalogo/PryoetosLotesGPH", headers=headers_api)
        todos_los_proyectos = resp_proyectos.json().get("proyectos", [])
        
        peticiones = []
        for p in todos_los_proyectos:
            if p.get("nproyecto") in PROYECTOS_PERMITIDOS:
                peticiones.append({
                    "id_proy": str(p.get("idProy", p.get("id_proyecto", ""))),
                    "idCondominio": int(p.get("idCond", p.get("id_condominio", 0))),
                    "empresa": None,
                    "origen": "Postventa"
                })

        print(f"🎯 Se prepararon {len(peticiones)} peticiones para postventa.")

        # ==========================================
        # FASE 3: DESCARGA MASIVA CONCURRENTE (Nivel PRO)
        # ==========================================
        print("📥 Descargando contactos en paralelo...")
        datos_crudos = []
        url_contactos = "https://api-cobranza.gphsis.com/index.php/PosVenta/Contactos/"
        
        with ThreadPoolExecutor(max_workers=10) as executor:
            futuros = [executor.submit(fetch_contactos, session, url_contactos, req, headers_api) for req in peticiones]
            for futuro in as_completed(futuros):
                datos_crudos.extend(futuro.result())

        df_completo = pd.DataFrame(datos_crudos)
        print(f"📊 Se descargaron {len(df_completo)} registros totales.")

        # ==========================================
        # FASE 4: LIMPIEZA Y TRANSFORMACIÓN DE DATOS
        # ==========================================
        print("🧹 Mapeando a las columnas de Google Sheets...")
        # Mapeamos los nombres crudos de la API a los encabezados requeridos
        columnas_api = ["nproyecto", "siglas", "condominio", "lote", "ncliente", "isEmpresa", "cemail", "ccelular", "cfijo", "estatus", "adeudo", "calle", "numExt", "colonia", "municipio", "estado", "cod_post", "Reflote", "ClaveCat"]
        nombres_finales = ["Proyecto", "Siglas", "Condominio", "Lote", "Cliente", "Tipo Persona", "Email", "Celular", "Fijo", "Estatus", "Adeudo", "Calle", "Num Ext", "Colonia", "Municipio", "Estado", "CP", "Ref Lote", "Clave Catastral"]
        
        # Validar si las columnas existen (por si algún valor viene vacío en el JSON)
        for col in columnas_api:
            if col not in df_completo.columns:
                df_completo[col] = ""

        df_mapeado = df_completo[columnas_api].copy()
        df_mapeado.fillna("", inplace=True)
        df_mapeado.columns = nombres_finales

        # ==========================================
        # FASE 5: GOOGLE SHEETS
        # ==========================================
        print("☁️ Conectando a Google Sheets...")
        credenciales_json = json.loads(os.environ["CREDENCIALES_GOOGLE"])
        creds = service_account.Credentials.from_service_account_info(credenciales_json, scopes=['https://www.googleapis.com/auth/spreadsheets', 'https://www.googleapis.com/auth/drive'])
        gc = gspread.authorize(creds)
        
        libro = gc.open_by_key(ID_HOJA_CALCULO)
        link_sheets = f"https://docs.google.com/spreadsheets/d/{ID_HOJA_CALCULO}/edit"
        
        # Intentar abrir la hoja, si no existe la crea
        try:
            hoja_contactos = libro.worksheet(HOJA_DESTINO)
        except gspread.exceptions.WorksheetNotFound:
            hoja_contactos = libro.add_worksheet(title=HOJA_DESTINO, rows="1000", cols="20")
        
        # Vaciar y pegar respetando encabezados (A1:S1)
        print("⏳ Actualizando tabla en Sheets...")
        hoja_contactos.clear()
        set_with_dataframe(hoja_contactos, df_mapeado, row=1, include_column_header=True)

        # Formatear el encabezado
        hoja_contactos.format("A1:S1", {"backgroundColor": {"red": 0.85, "green": 0.88, "blue": 0.95}, "textFormat": {"bold": True}})

        # ==========================================
        # FASE 6: RESPALDO EN GOOGLE DRIVE
        # ==========================================
        print("📁 Subiendo a Drive...")
        nombre_archivo = f"Respaldo_Contactos_{datetime.now().strftime('%Y-%m-%d')}.xlsx"
        df_mapeado.to_excel(nombre_archivo, index=False)
        
        drive_service = build('drive', 'v3', credentials=creds)
        file_metadata = {'name': nombre_archivo, 'parents': [ID_CARPETA_DRIVE]}
        media = MediaFileUpload(nombre_archivo, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        
        archivo_subido = drive_service.files().create(body=file_metadata, media_body=media, fields='id, webViewLink', supportsAllDrives=True).execute()
        link_respaldo_drive = archivo_subido.get('webViewLink')

        # ==========================================
        # FASE 7: ENVÍO DE CORREO
        # ==========================================
        print("✉️ Generando reporte por correo...")
        cuerpo_correo = f"""
        <html>
          <body style="font-family: 'Segoe UI', sans-serif; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: 0 auto; background-color: #ffffff; border-radius: 10px; overflow: hidden;">
                <div style="background-color: #8E44AD; color: #ffffff; padding: 25px 20px; text-align: center;">
                    <h2 style="margin: 0;">👥 Bot de Contactos Postventa</h2>
                    <p style="margin: 5px 0 0 0;">Extracción masiva finalizada</p>
                </div>
                <div style="padding: 30px 20px;">
                    <p>Hola Alexis,</p>
                    <p>La base de datos de contactos de los {len(PROYECTOS_PERMITIDOS)} proyectos permitidos ha sido actualizada con éxito.</p>
                    <div style="background-color: #f8f9fa; border: 1px solid #e9ecef; border-radius: 8px; padding: 15px; margin-bottom: 25px; text-align: center;">
                        <h3 style="margin: 0; color: #333;">Total de Contactos Extraídos</h3>
                        <p style="font-size: 28px; color: #8E44AD; font-weight: bold; margin: 10px 0;">{len(df_mapeado):,}</p>
                    </div>
                    <div style="text-align: center;">
                        <a href="{link_sheets}" style="background-color: #27AE60; color: white; text-decoration: none; padding: 10px 20px; border-radius: 5px; font-weight: bold;">📊 Ver en Google Sheets</a>
                        <a href="{link_respaldo_drive}" style="background-color: #2980B9; color: white; text-decoration: none; padding: 10px 20px; border-radius: 5px; font-weight: bold;">💾 Descargar Excel</a>
                    </div>
                </div>
            </div>
          </body>
        </html>
        """
        enviar_correo("👥 Base de Contactos Actualizada", cuerpo_correo, ["aux.adm6@gph.mx"])
        print("✅ ¡EXTRACCIÓN TOTAL CUMPLIDA!")

    except Exception as e:
        error_html = f"<html><body><h2 style='color:red;'>🚨 Error en Bot de Contactos</h2><p>{str(e)}</p></body></html>"
        enviar_correo("🚨 Fallo en Bot de Contactos", error_html, ["aux.adm6@gph.mx"])
        raise e

if __name__ == "__main__":
    ejecutar_bot()