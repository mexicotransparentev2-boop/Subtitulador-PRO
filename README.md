# Subtitulador PRO V2.3

Subtítulos automáticos en español para Windows: eliminación de silencios, guion original, revisión, diccionario de correcciones y estilos de texto.

## Generar el portable de prueba
1. Sube los archivos de este ZIP descomprimido a la raíz del repositorio, incluyendo `.github/workflows/compilar.yml`.
2. Si GitHub no acepta la carpeta oculta, crea el archivo `.github/workflows/compilar.yml` desde Agregar archivo > Crear nuevo archivo y pega el contenido de `compilar.yml`.
3. Abre Acciones > Compilar Subtitulador PRO para Windows > Ejecutar flujo de trabajo.
4. Tras finalizar correctamente, descarga el artefacto `Subtitulador_PRO_V23_Portable_PRUEBA`. Descomprime y ejecuta el EXE conservando `_internal`.

La compilación se prepara para Windows x64; no ha sido ejecutada todavía. La primera carga de cada modelo requiere internet. No publiques el binario hasta probarlo en equipos reales y revisar las licencias de redistribución. El flujo no publica automáticamente lanzamientos ni instala actualizaciones en los equipos.
