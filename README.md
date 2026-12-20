# 💰 Finanzas Personales

**Una app web sencilla para controlar tu presupuesto, tus gastos y tu ahorro mes a mes, usando una hoja de Google Sheets como base de datos.**

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.68+-FF4B4B?logo=streamlit&logoColor=white)
![Google Sheets](https://img.shields.io/badge/Datos-Google%20Sheets-34A853?logo=googlesheets&logoColor=white)
![License: MIT](https://img.shields.io/badge/Licencia-MIT-yellow.svg)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshot-dark.png">
  <img alt="Resumen mensual: métricas de ingresos, ahorros utilizados, gastos y ahorro, gráfica de gastos y ahorro por mes y gasto por categoría frente al presupuesto" src="docs/screenshot-light.png">
</picture>

<sub>Captura con datos de ejemplo. Se muestra en modo claro u oscuro según el tema de tu GitHub.</sub>

---

## ¿Para qué sirve?

Muchas personas llevan sus finanzas en una hoja de cálculo que con el tiempo se vuelve difícil de mantener: fórmulas que se rompen, pestañas duplicadas y gráficas que hay que rehacer cada mes.

**Finanzas Personales** pone una interfaz clara encima de esa hoja. Tú registras ingresos y gastos desde un formulario, y la app calcula el resto:

- **¿Cuánto entró y cuánto salió este mes?**
- **¿Qué parte son gastos fijos (renta, servicios) y qué parte variables (comida, ocio)?**
- **¿Voy dentro del presupuesto en cada categoría?**
- **¿Cuánto estoy ahorrando y cómo evoluciona mes a mes?**

Los datos siguen siendo **tuyos y legibles**: viven en una hoja de Google Sheets en tu propio Drive. Puedes abrirla, editarla a mano o exportarla a Excel cuando quieras, sin quedar atado a la app.

## Funcionalidades

| | |
|---|---|
| 📊 **Resumen mensual** | Ingresos, ahorros utilizados, gastos totales, fijos y variables, ahorro y porcentaje de ahorro del mes, más la fecha hasta la que llegan los datos del banco. Se abre en el último mes cerrado. |
| 💳 **Ahorros utilizados** | El dinero que pasas de tus otras cuentas a la principal para cubrir compras grandes se muestra aparte: no cuenta como ingreso ni altera el ahorro del mes. Las salidas hacia tus otras cuentas se guardan como «Envío a otra cuenta». |
| 📈 **Gráficas** | Gastos y ahorro de los últimos 12 meses, y gasto por categoría comparado con el presupuesto. |
| ➕ **Registro rápido** | Formulario para añadir ingresos y gastos, con categorías propias. |
| 🔁 **Gastos fijos recurrentes** | Copia en un clic los gastos fijos del mes anterior al mes actual. |
| 🎯 **Presupuesto por mes** | Monto mensual por categoría con historial. Al guardar eliges entre «desde este mes en adelante» y «solo para este mes» (un extra puntual: el mes siguiente vuelve a su valor). Los meses anteriores no se alteran. Alerta cuando se excede. |
| 📥 **Importar estado de cuenta** | Sube el PDF de Banco General: valida que los saldos cuadren, omite lo ya importado, aprende tus categorías como reglas y te deja revisar con ✅ antes de guardar. Las transferencias entre tus cuentas no cuentan como ingreso ni gasto. Por ahora solo lee estados de **Banco General (Panamá)**. |
| ✨ **Sugerencias con IA** *(opcional)* | Con una API key de Anthropic, Claude propone la categoría de los comercios nuevos. Solo recibe descripciones enmascaradas, y lo que apruebes queda como regla para la próxima vez. Sin key, todo funciona igual con reglas y a mano. |
| 📋 **Movimientos** | Lista por mes donde puedes corregir tipo, clase y categoría (el monto, la fecha y la descripción no se tocan), recordar la corrección como regla para próximos estados, y borrar. |
| 🖥️ **Como app de escritorio** *(Windows)* | Un acceso directo abre la app en su propia ventana, con el servidor oculto, y lo apaga al cerrarla. |
| 🌗 **Modo día / noche** | Sigue el tema del sistema o se cambia manualmente. |

## Cómo funciona

```mermaid
flowchart LR
    U([Usuario]) -->|navegador| A[App Streamlit<br/>app.py]
    A -->|lee / escribe<br/>sheets.py + gspread| G[(Google Sheets<br/>en tu Drive)]
    S[[Cuenta de servicio<br/>de Google]] -. autoriza .-> A
    P[/PDF del banco/] -->|parser_bg.py<br/>en tu equipo| A
    A -. "opcional: solo texto<br/>enmascarado (llm.py)" .-> L[Claude API]
```

- **Interfaz:** [Streamlit](https://streamlit.io) en Python, con gráficas hechas en [Altair](https://altair-viz.github.io).
- **Datos:** una hoja de Google Sheets con tres pestañas (`Movimientos`, `Presupuesto` y `Reglas`), que la app crea automáticamente la primera vez.
- **Acceso:** una *cuenta de servicio* de Google con permiso de editor **solo sobre esa hoja**. La app no tiene acceso al resto de tu Drive.

## Puesta en marcha

### Requisitos

- Python 3.10 o superior (probado con 3.13)
- Una cuenta de Google

### 1. Clonar e instalar

```bash
git clone https://github.com/javiergilmr/personal-finance.git
cd personal-finance
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Preparar Google (una sola vez)

1. En [Google Cloud Console](https://console.cloud.google.com/), crea un proyecto.
2. En **APIs & Services → Library**, activa **Google Sheets API** y **Google Drive API**.
3. En **IAM & Admin → Service Accounts**, crea una cuenta de servicio sin roles.
4. Dentro de la cuenta, ve a **Keys → Add key → Create new key → JSON**. Se descarga un archivo `.json`.
5. Crea una hoja de cálculo vacía en Google Drive, pulsa **Share** y añade como **Editor** el `client_email` que aparece en el JSON.

### 3. Configurar las credenciales

Copia la plantilla de configuración:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Después rellena `.streamlit/secrets.toml`:

- `spreadsheet_id`: el ID que aparece en la URL de tu hoja, entre `/d/` y `/edit`.
- `[gcp_service_account]`: los valores del archivo JSON.

### 4. Ejecutar

```bash
streamlit run app.py
```

La app se abre en <http://localhost:8501>.

**En Windows, como app:** ejecuta una vez `powershell -ExecutionPolicy Bypass -File .\crear-acceso-directo.ps1`. Crea el acceso directo «Finanzas Personales» en el Escritorio y el menú Inicio: abre la app en su propia ventana (Edge o Chrome) y, al cerrarla, apaga el servidor. Su registro queda en `%LOCALAPPDATA%\FinanzasPersonales\servidor.log`.

**Sugerencias con IA (opcional):** añade `anthropic_api_key` (y, si quieres, `anthropic_model`) a `secrets.toml`, o define la variable de entorno `ANTHROPIC_API_KEY`.

## Publicar en internet (opcional)

La app se puede desplegar gratis en [Streamlit Community Cloud](https://share.streamlit.io):

1. Crea una app desde este repositorio, con `app.py` como archivo principal.
2. En **Advanced settings → Secrets**, pega el contenido de tu `secrets.toml`.
3. En **Settings → Sharing**, limita el acceso a tu correo. La app muestra datos financieros personales: **no la dejes pública**.

Cada `git push` a `main` actualiza la app publicada automáticamente.

## Estructura del proyecto

```
├── app.py                         # Interfaz: resumen, registro, movimientos y presupuesto
├── sheets.py                      # Lectura y escritura en Google Sheets
├── importar_ui.py                 # Pestaña Importar: revisión y guardado
├── parser_bg.py                   # Lector de PDF de Banco General (con validación de saldos)
├── clasificador.py                # Reglas aprendidas + reglas integradas
├── llm.py                         # Sugerencias de categoría con Claude (opcional) y enmascarado de datos
├── tests/                         # python -m unittest discover tests
├── iniciar.bat                    # Lanzador de escritorio (Windows)
├── iniciar-oculto.vbs             # Igual, sin ventana de consola
├── crear-acceso-directo.ps1       # Crea el acceso directo y usa assets/icono.ico
├── assets/ · docs/                # Icono y capturas del README
├── requirements.txt
└── .streamlit/
    ├── config.toml                # Temas claro y oscuro
    └── secrets.toml.example       # Plantilla de credenciales
```

### Formato de la hoja

| Pestaña | Columnas |
|---|---|
| `Movimientos` | `id`, `fecha` (AAAA-MM-DD), `tipo` (Ingreso / Gasto / Ahorro utilizado / Transferencia; «Ahorro utilizado» es dinero que entra desde tus otras cuentas y no cuenta como ingreso), `clase` (Fijo / Variable), `categoria`, `descripcion`, `monto`, `clave` (identifica lo importado de un PDF) |
| `Reglas` | `patron` (texto que debe contener la descripción), `tipo`, `clase`, `categoria` |
| `Presupuesto` | `categoria`, `monto` (mensual), `desde` (AAAA-MM; vacío = desde siempre) |

El presupuesto guarda su historial: cada fila indica desde qué mes aplica un monto, así que cambiarlo no altera los meses anteriores.

Puedes editar la hoja directamente. Para ver los cambios en la app, pulsa **🔄 Recargar datos**.

## Seguridad y privacidad

- `.streamlit/secrets.toml` y los archivos `.json` están en `.gitignore`, así que **nunca se suben al repositorio**.
- La cuenta de servicio solo puede acceder a las hojas que compartas explícitamente con ella.
- No hay servidores ni bases de datos de terceros: tus datos están únicamente en tu Google Drive.
- Los PDF se leen en tu equipo y no se guardan: solo se guardan los movimientos que apruebas.
- **Excepción, solo si activas las sugerencias con IA:** se envían a Anthropic las descripciones de los comercios *nuevos*, **enmascaradas**: sin números de cuenta ni tarjeta, sin tu nombre y sin nombres de terceros (`[PERSONA]`). Antes de enviar, la app te muestra exactamente qué saldrá. Los montos individuales, las fechas y tu historial no se envían. Sin `anthropic_api_key` no sale nada de tu Drive.

## Licencia

Este proyecto se distribuye bajo la licencia [MIT](LICENSE). Puedes usarlo, modificarlo y compartirlo libremente.
