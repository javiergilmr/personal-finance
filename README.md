# Finanzas personales

App web (Streamlit) para llevar presupuesto, ingresos, gastos fijos y variables,
y ver cuánto gastas y ahorras cada mes. Los datos viven en una **hoja de Google
Sheets** en tu Drive.

## 1. Preparar Google (una sola vez)

1. Entra en <https://console.cloud.google.com/> y crea un proyecto (p. ej. `finanzas`).
2. En **APIs y servicios → Biblioteca**, activa **Google Sheets API** y **Google Drive API**.
3. En **APIs y servicios → Credenciales → Crear credenciales → Cuenta de servicio**,
   crea una (sin roles). Entra en ella → pestaña **Claves → Agregar clave → JSON**.
   Se descarga un archivo `.json`: guárdalo fuera del repositorio.
4. Crea una hoja de cálculo vacía en Google Drive (p. ej. `Finanzas`).
5. Pulsa **Compartir** en la hoja y añade el `client_email` del JSON
   (algo como `xxx@finanzas.iam.gserviceaccount.com`) como **Editor**.

## 2. Configurar la app

```powershell
copy .streamlit\secrets.toml.example .streamlit\secrets.toml
```

Abre `.streamlit/secrets.toml` y rellena:
- `spreadsheet_id`: el ID de la URL de tu hoja.
- La sección `[gcp_service_account]` con los valores del JSON.

La app crea sola las pestañas `Movimientos` y `Presupuesto` la primera vez.

## 3. Ejecutar

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

Se abre en <http://localhost:8501>.

## Estructura de la hoja

| Pestaña | Columnas |
|---|---|
| Movimientos | id, fecha (AAAA-MM-DD), tipo (Ingreso/Gasto), clase (Fijo/Variable), categoria, descripcion, monto |
| Presupuesto | categoria, monto (mensual) |

Puedes editar la hoja a mano; pulsa **🔄 Recargar datos** en la app para ver los cambios.
