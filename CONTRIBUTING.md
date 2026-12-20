# Cómo contribuir

¡Gracias por tu interés! Este es un proyecto personal, pero las ideas, los reportes de errores y los cambios son bienvenidos.

## Antes de empezar

- **Nunca publiques datos reales.** Ni en issues, ni en PRs, ni en capturas, ni en pruebas: nada de números de cuenta o tarjeta, nombres, montos reales, estados de cuenta en PDF ni el contenido de tu `secrets.toml`. Usa siempre datos inventados.
- Para algo grande (un banco nuevo, un cambio de interfaz), abre primero un issue y lo hablamos antes de que inviertas tiempo.

## Preparar el entorno

Sigue la [puesta en marcha del README](README.md#puesta-en-marcha). Para desarrollar no necesitas tu hoja real: las pruebas usan datos inventados y no tocan Google.

```bash
pip install -r requirements.txt
python -m unittest discover tests
```

## Flujo de trabajo

1. Haz un fork y crea una rama **desde `dev`** (por ejemplo `feature/mi-cambio`).
2. Haz tus cambios, con pruebas si tocan lógica (parser, clasificador, presupuesto).
3. Comprueba que `python -m unittest discover tests` pasa.
4. Abre el PR **hacia `dev`**. A `main` solo se entra desde `dev`; cualquier otro PR a `main` se cierra solo.

## Criterios

- **Pruebas con datos ficticios.** Si añades un caso del banco, inventa los nombres, cuentas y montos (por ejemplo `ANA PEREZ`).
- **Privacidad primero.** Lo que se envíe a la IA opcional debe pasar por el enmascarado de `llm.py`. Cualquier cambio ahí necesita su prueba.
- **Idioma:** la interfaz y la documentación están en español.
- **Cambios pequeños y enfocados.** Un PR, una idea.

## Añadir un banco nuevo

Hoy solo se leen estados de Banco General (Panamá). Para otro banco hace falta un lector como `parser_bg.py`: devuelve los movimientos y **valida que los saldos cuadren**. Escríbelo contra un PDF de ejemplo con datos inventados y añade sus pruebas.

## Reportar un error o proponer una mejora

Usa las plantillas al abrir un [issue](../../issues/new/choose). Cuanto más concreto seas (qué hiciste, qué esperabas, qué pasó), más rápido se puede resolver.
