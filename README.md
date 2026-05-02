# 🚀 Python API Scraper & Automation Bot

Bot automatizado desarrollado en **Python** diseñado para la extracción concurrente de datos desde una API privada, transformación de datos con Pandas y sincronización en la nube mediante Google Sheets y Google Drive.

## 🧠 Arquitectura y Flujo de Trabajo
Este proyecto está completamente orquestado por **GitHub Actions** para ejecutarse de manera desatendida (CRON) todos los días.

1. **Autenticación (JWT):** Inicio de sesión automatizado en la API de origen.
2. **Scraping Concurrente:** Uso de `concurrent.futures.ThreadPoolExecutor` para realizar múltiples peticiones HTTP en paralelo, reduciendo el tiempo de extracción en un 80%.
3. **Data Cleaning:** Procesamiento y limpieza de datos JSON nidados utilizando `Pandas`.
4. **Data Pipeline:** Volcado directo de la data transformada a **Google Sheets API** respetando formatos y estructuras.
5. **Backups Automatizados:** Generación de un archivo `.xlsx` en memoria y subida directa a **Google Drive API**.
6. **Reporting:** Envío de un resumen en formato HTML vía **SMTP** notificando métricas clave de la ejecución.

## 🛠️ Tecnologías Utilizadas
* **Lenguaje:** Python 3.10
* **Librerías principales:** `requests`, `pandas`, `gspread`, `google-api-python-client`
* **CI/CD & Automatización:** GitHub Actions
* **Almacenamiento:** Google Sheets / Google Drive

## 🔒 Seguridad (Mejores Prácticas)
Toda la información sensible (Credenciales de GCP, Passwords de SMTP, Payloads de la API) está excluida del código fuente y administrada de forma segura a través de **GitHub Secrets**.